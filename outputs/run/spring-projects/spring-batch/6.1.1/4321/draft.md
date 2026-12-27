## 課題概要

チャンク指向ステップの `retryLimit` について、リファレンスドキュメントの説明と実際の動作が食い違っていた、という報告です（[#4321](https://github.com/spring-projects/spring-batch/issues/4321)）。押さえておきたい点は次の2つです。

- **適用単位**：処理（`ItemProcessor`）ではアイテム単位、書き込み（`ItemWriter`）ではチャンク単位で上限が適用される
- **数え方**：v5 では「最初の試行を含む総試行回数」、v6 では「最初の試行の後のリトライ回数」を表す

### 報告された設定

チャンクサイズは2、リトライ上限は3です。

```java
return new StepBuilder("step1", jobRepository)
        .<String, String>chunk(2, transactionManager)
        .reader(itemReader())
        .writer(itemWriter())
        .faultTolerant()
        .retryLimit(3)
        .retry(Exception.class)
        .build();
```

`faultTolerant()` は、例外発生時のリトライやスキップをステップで使えるようにする設定です。[当時の公式ドキュメント](https://docs.spring.io/spring-batch/docs/current/reference/html/step.html#retryLogic)には「Stepでは、個々のアイテムをリトライできる回数に上限を設定できます」とあり、アイテムごとに上限が数えられるように読めました。

### 観測された動作

報告者のサンプルでは、書き込み時の失敗が次のように積み上がりました。

| 書き込みの試行 | アイテム1 | アイテム2 | 例外の累計 |
|---|---|---|---|
| 1回目 | 例外 | 未到達 | 1 |
| 2回目 | 例外 | 未到達 | 2 |
| 3回目 | 成功 | 例外 | 3（ステップが失敗） |

**アイテム2は初めての失敗だったにもかかわらず、ステップ全体が失敗しています。** アイテム1の失敗で、上限のうち2回分がすでに消費されていたためです。

```plantuml
@startuml
participant "ステップ" as Step
participant "ItemProcessor" as Processor
participant "ItemWriter" as Writer

note over Step, Writer: v5 / チャンクサイズ2 / retryLimit(3)

group 1回目の試行
  Step -> Processor : アイテム1、2を処理
  Step -> Writer : チャンク[1, 2]を書き込み
  Writer --> Step : アイテム1で例外（累計1）
end

group 2回目の試行
  Step -> Processor : アイテム1、2を処理
  Step -> Writer : チャンク[1, 2]を書き込み
  Writer --> Step : アイテム1で例外（累計2）
end

group 3回目の試行
  Step -> Processor : アイテム1、2を処理
  Step -> Writer : チャンク[1, 2]を書き込み
  note right of Writer : アイテム1は成功
  Writer --> Step : アイテム2で例外（累計3）
end

note over Step : 上限に達し、ステップが失敗
@enduml
```

このとき `ExhaustedRetryException` が出力されています。これはリトライの上限を使い切ったことを示す例外です。今回のメッセージには、元の例外がスキップ対象ではない（not skippable）ことも示されています。

## 原因

動作とドキュメントの記述が、次の2点でずれていました。

1. **書き込みの上限はチャンク全体で共有される**
   `ItemWriter` は、アイテムを1件ずつではなくチャンクのまとまりで受け取ります。そのため書き込み時のリトライもチャンク単位となり、チャンク内の全アイテムが同じ上限を共有します。一方、処理時の上限は各アイテムに個別に適用されます。
2. **v5 の上限は最初の試行を含む**
   `retryLimit(3)` は「最大3回の試行」、つまりリトライは最大2回です。報告者が指摘した「上限を n にしてもリトライは n-1 回」という現象は、この数え方によるものです。

メンテナーも、上限が「個々のアイテム」に対するものだというドキュメントの記述は正確ではなかったと認めています。

## 対応方針

issue で説明されている対応は、リトライ動作の変更ではなく**ドキュメントの明確化**です。v5 は OSS サポートが終了しているため、v6 向けに次の対応が行われました。

- v6 のリファレンスドキュメントで、リトライ上限の説明を明確化（コミット `040016b`）
- [移行ガイド](https://github.com/spring-projects/spring-batch/wiki/Spring-Batch-6.0-Migration-Guide#the-retry-limit-now-counts-retries-not-attempts)に、上限の数え方が変わったことを注記

### v5 と v6 の違い

| 観点 | v5 | v6 |
|---|---|---|
| 読み込み | リトライされない | アイテム単位 |
| 処理 | アイテム単位 | アイテム単位 |
| 書き込み | チャンク単位 | チャンク単位 |
| `retryLimit(3)` の意味 | 最大3回の試行（リトライ2回） | 最大4回の試行（リトライ3回） |

v6 の新しいチャンク指向ステップは、Spring Framework 7 のリトライサポートを基盤としています。リトライ回数などの状態は `RetryTemplate#execute` の呼び出しごとに作られます。ステップはこの呼び出しを、読み込みごと、アイテムの処理ごと、チャンクの書き込みごとに1回行うため、上表の適用単位になります。

### 業務への影響

以下は、issue の説明から導ける実務上の注意点です。

- **v6 への移行時は `retryLimit` の値を見直す**：同じ値のままだと、最大試行回数が1回増えます。v5 と同じ総試行回数にするには、値を1減らします（例：`retryLimit(3)` → `retryLimit(2)`）。
- **書き込みの上限はチャンク単位で見積もる**：複数のアイテムが別々に失敗しても、同じ上限が消費されます。チャンク内で一時的なエラーが重なりやすい場合は、特に注意が必要です。

### issue 本文と diff の齟齬

提供された diff は、issue の内容と一致していません。diff の参照先は [PR #151](https://github.com/spring-projects/spring-batch/pull/151) で、内容は次の JMS 用リーダーの新規追加です。

- `CountingJmsItemReader`：`JmsItemReader` を継承し、読み込み件数が `maxItems` に達すると `null` を返す
- `StatefulJmsItemReader`：`AbstractItemCountingItemStreamItemReader` を継承し、`JmsOperations` 経由でメッセージを受信する

リトライ上限やドキュメントに関する変更は含まれておらず、誤って紐付けられた diff と推測されます。そのため、上記の対応方針は issue 本文とコメントに基づいており、`040016b` の具体的な変更内容は確認できていません。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**：v5 系（詳細なバージョンは issue に記載なし）
- **バグが発生したコミット**：入力情報からは特定できないため、リンクは記載していません。`040016b` はドキュメントを明確化した側のコミットです。

この issue には `type: bug` に加えて `in: documentation` ラベルも付いています。メンテナーが不正確と認めたのは、ドキュメントの記述です。

修正側の情報としては、マイルストーンが 6.1.1 に設定され、6.0.x へのバックポート用ラベル（`for: backport-to-6.0.x`）が付いています。バックポートが実施済みかどうかは、入力情報からは確認できません。
