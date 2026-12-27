## 課題概要

チャンク指向ステップの `retryLimit` について、「何に対する上限か（適用単位）」と「何を数えるか（数え方）」が、リファレンスドキュメントの説明と実際の動作で食い違っていたという課題です（[#4321](https://github.com/spring-projects/spring-batch/issues/4321)）。

[ドキュメント](https://docs.spring.io/spring-batch/docs/current/reference/html/step.html#retryLogic)には「個々のアイテムをリトライできる回数に上限を設定できる」という趣旨の記載がありました。しかし報告者が確認した動作は、次のとおりです。

- 書き込みで失敗した場合、上限はアイテム単位ではなく**チャンク単位**で適用される
- 上限を n にしても、リトライは **n-1 回**しか行われない

### 報告された設定

チャンクサイズは2、リトライ上限は3です。

```java
@Bean
public Step step1(JobRepository jobRepository, PlatformTransactionManager transactionManager) {
	return new StepBuilder("step1", jobRepository)
				.<String, String>chunk(2, transactionManager)
				.reader(itemReader())
				.writer(itemWriter())
				.faultTolerant()
				.retryLimit(3)
				.retry(Exception.class)
				.build();
}
```

**補足**
- `faultTolerant()` は、リトライやスキップなど、例外発生時もステップを継続するための設定を有効にするメソッドです。
- チャンク指向ステップでは、ライターにはアイテムが1件ずつではなく、チャンクとしてまとめて渡されます。
- 「試行回数」は初回を含む実行回数、「リトライ回数」は初回を除いたやり直しの回数です。3回試行した場合、リトライは2回です。

### 再現サンプルでの動作

報告者の再現サンプル（[spring-batch-mcve.zip](https://github.com/spring-projects/spring-batch/files/11520066/spring-batch-mcve.zip)）では、アイテム2の失敗は1回だけなのに、ステップが失敗しています。

| 書き込み試行 | アイテム1 | アイテム2 | 累計例外数 |
|---|---|---|---|
| 1回目 | 失敗 | 未到達 | 1 |
| 2回目 | 失敗 | 未到達 | 2 |
| 3回目 | 成功 | 失敗 | 3（上限に達し、`ExhaustedRetryException` でステップが失敗） |

処理の流れは次のとおりです。書き込みに失敗すると、チャンク内のアイテムの処理からやり直しています。

```plantuml
@startuml
participant "ステップ" as Step
participant "プロセッサー" as Processor
participant "ライター" as Writer

note over Step, Writer
v5 / retryLimit(3)
書き込みの上限はアイテム1・2で共有
end note

loop 書き込み試行 1〜2回目
  Step -> Processor : アイテム1、2を処理
  Processor --> Step : 処理結果
  Step -> Writer : チャンク [1, 2] を書き込み
  Writer --> Step : アイテム1で例外
end

Step -> Processor : アイテム1、2を処理
Processor --> Step : 処理結果
Step -> Writer : チャンク [1, 2] を書き込み（3回目）
note right of Writer : アイテム1は成功
Writer --> Step : アイテム2で例外
Step -> Step : 上限に到達\nExhaustedRetryException で失敗
@enduml
```

## 原因

直接の原因は、リファレンスドキュメントが `retryLimit` の次の2点を正確に説明していなかったことです。メンテナーも、上限を「個々のアイテム」に対するものとした記述は正確ではなかったと認めています。

1. **適用単位が処理と書き込みで異なる**
   - 処理では、上限は各アイテムに適用されます。
   - 書き込みでは、ライターがチャンクの全アイテムとともに呼び出されるため、アイテム同士が同じ上限を共有します。再現サンプルの失敗はすべてライターで発生していたので、チャンク単位の動作として観測されました。
2. **v5の上限は、初回を含む試行の合計回数である**
   - `retryLimit(3)` は最大3回の試行、つまり2回のリトライを意味します。これが「n-1回」になる理由です。

## 対応方針

### ドキュメントの明確化

issueのコメントによると、対応は次の2点です。

- v6のリファレンスドキュメントで、この点を明確化（コミット `040016b`）
- [移行ガイド](https://github.com/spring-projects/spring-batch/wiki/Spring-Batch-6.0-Migration-Guide#the-retry-limit-now-counts-retries-not-attempts)に注記を追加

v5はOSSサポートが終了しているため、v6のドキュメントが対象になりました。`040016b` の差分は入力に含まれておらず、具体的な変更箇所や文言は確認できていません。

### v5とv6の違い

処理はアイテム単位、書き込みはチャンク単位という区分は、v6でも変わりません。変わったのは上限の数え方と、読み取りもリトライできるようになった点です。

| 観点 | v5 | v6 |
|---|---|---|
| 読み取り | リトライなし | アイテム単位 |
| 処理 | アイテム単位 | アイテム単位 |
| 書き込み | チャンク単位 | チャンク単位 |
| 上限の数え方 | 初回を含む試行回数 | 初回より後のリトライ回数 |
| `retryLimit(3)` の意味 | 最大3回試行（リトライ2回） | 最大4回試行（リトライ3回） |

v6の新しいチャンク指向ステップは、Spring Framework 7のリトライサポートの上に構築されています。リトライ回数などの状態は `RetryTemplate#execute` の呼び出しごとに作られます。ステップはこの呼び出しを、読み取りごと、アイテムの処理ごと、チャンクの書き込みごとに1回行うため、上限の適用単位も上の表のとおりになります。

### 業務への影響

- **書き込みで失敗しうるステップ**: 上限はチャンク内の全アイテムで共有されます。1つのチャンクで複数のアイテムが一時的なエラーを起こすと、各アイテムの失敗が少なくても上限に達することがあります。`retryLimit` はチャンク全体の失敗回数を想定して決める必要があります。
- **v5からv6へのアップグレード**: `retryLimit` を同じ値のままにすると、最大試行回数が1回増えます。上記の数え方から導くと、v5と同じ総試行回数にするには値を1減らします（例: v5の `retryLimit(3)` は、v6では `retryLimit(2)` に相当）。

### issue本文とdiffの齟齬

> **注記**: 入力のdiffは[PR #151](https://github.com/spring-projects/spring-batch/pull/151)のもので、このissueの内容と対応していません。変更内容はJMS用リーダー（`CountingJmsItemReader`、`StatefulJmsItemReader`）とテストの新規追加のみで、リトライや `retryLimit`、リファレンスドキュメントの変更は含まれません。issueのコメントにもPR #151への言及はなく、誤って紐付けられた可能性があります（推測）。そのため、この要約ではdiffを対応内容の根拠にせず、issueの本文とコメントに基づいて記載しています。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: v5系（詳細なバージョンはissueに記載なし）。メンテナーが、報告された動作をv5の動作として説明しています。
- **バグが発生したコミット**: 入力からは特定できないため、リンクは記載していません。なお、`040016b` はドキュメントを明確化した対応側のコミットです。

このissueには `type: bug` ラベルが付いていますが、`in: documentation` ラベルもあり、コメントで示されている対応はドキュメントの明確化です。リトライ処理自体のコード修正は、入力からは確認できません。
