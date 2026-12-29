*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:41:12に生成されました。*

# アイテムハンドラーがリスナーアノテーションも持つ場合、インターフェースのリスナーコールバックが2回呼び出される

## 課題概要

リスナーインターフェース（例: `ItemProcessListener`）の**コールバックが、アイテムごとに2回呼び出される**バグです（[#5466](https://github.com/spring-projects/spring-batch/issues/5466)）。`ItemReader`、`ItemProcessor`、`ItemWriter`のいずれかが、リスナーインターフェースの実装とリスナーアノテーション（例: `@BeforeStep`）付きメソッドの両方を持つ場合に起こります。アノテーション付きメソッド自体は1回しか呼ばれません。

**用語の補足**

- **`StepListener`**: ステップ実行中の各タイミングで処理を差し込むリスナーの親インターフェースです。`ItemProcessListener`はそのサブインターフェースで、アイテム処理の前後に`beforeProcess`／`afterProcess`が呼ばれます。
- **リスナーアノテーション**: インターフェースを実装しなくても、`@BeforeStep`などをメソッドに付けるだけでコールバックとして扱われる仕組みです。
- **リスナーの自動登録**: ステップに設定したreader／processor／writerがリスナーを兼ねている場合、ビルダーが自動でリスナーとして登録します。今回の問題は、この自動登録の処理で起きています。

issueの再現コードで、アイテム`1`と`2`を処理したときの呼び出し結果は次のとおりです。

| processorの実装 | 呼び出し結果 |
|---|---|
| `ItemProcessListener`のみ実装 | `beforeProcess:1`, `afterProcess:1`, `beforeProcess:2`, `afterProcess:2` |
| `@BeforeStep`を追加（修正前） | `beforeStep`, `beforeProcess:1`, `beforeProcess:1`, `afterProcess:1`, `afterProcess:1`, `beforeProcess:2`, `beforeProcess:2`, `afterProcess:2`, `afterProcess:2` |
| `@BeforeStep`を追加（期待される動作） | `beforeStep`, `beforeProcess:1`, `afterProcess:1`, `beforeProcess:2`, `afterProcess:2` |

**業務への影響**

件数カウンターやファイル出力など、状態を蓄積するリスナーでは結果が二重になります。例えば、`afterProcess`で処理件数を数えていると実際の2倍になり、ログや監査ファイルに書き出していると同じ行が2回出ます。二重になるのはリスナーのコールバックで行う処理であり、`process`自体が2回呼ばれるわけではありません。それでもジョブは正常に完了するため、気付きにくい点が厄介です。

5.2.xからのリグレッション（以前は正しく動いていた機能の退行）とされているので、5.2.xからアップグレードする場合は、リスナーインターフェースとリスナーアノテーションを1つのクラスで併用しているreader／processor／writerがないか確認しておくとよいでしょう。

該当するクラスがあれば、修正を含むバージョンに上げてください。すぐに上げられない場合は、原因から考えると、リスナーの書き方をインターフェースかアノテーションのどちらか一方にそろえれば、二重登録の条件から外れます。

## 原因

`ChunkOrientedStepBuilder`の`addAsStreamAndListener`メソッドにある、リスナー登録用の2つの分岐が**独立した`if`になっていて、両方とも実行されることがある**のが原因です。`ChunkOrientedStepBuilder`は、6.0系で`new StepBuilder(...).chunk(件数)`と書いたときに使われる、チャンク指向ステップ用のビルダーです。両方の条件を満たすオブジェクトは、次の2つの形で登録されます。

1. `instanceof StepListener`の分岐で、**生のオブジェクト**を登録
2. `StepListenerFactoryBean.isListener(...)`の分岐で、`StepListenerFactoryBean.getListener(...)`が返す**プロキシ**を登録

プロキシとは、呼び出しを受け取って本来のオブジェクト（ターゲット）に委譲する代理オブジェクトです。プロキシを生成する`AbstractListenerFactoryBean#getObject`は、アノテーションだけでなくインターフェースからもコールバックを解決します。そのため、プロキシも同じ`beforeProcess`などを同じターゲットに委譲し、結果として2回呼び出されます。

```plantuml
@startuml
title 修正前: beforeProcess が2回呼ばれる流れ
participant "ステップ" as Step
participant "プロキシ" as Proxy
participant "processor\n(生のオブジェクト)" as Target

note over Step
  生のオブジェクトとプロキシの
  両方がリスナーとして登録済み
end note

Step -> Target : beforeProcess(item)
note right of Target : 1回目
Step -> Proxy : beforeProcess(item)
Proxy -> Target : beforeProcess(item) を委譲
note right of Target : 2回目（重複）
Step -> Target : process(item)
@enduml
```

※ 生のオブジェクトとプロキシの呼び出し順は、説明のための一例です。

- **`@BeforeStep`のメソッドが1回で済む理由**: 生のオブジェクトは`@BeforeStep`に対応するインターフェースを実装しておらず、プロキシ経由でしか呼ばれないためです。
- **インターフェースのみの実装なら重複しない理由**: `getListener`が生のオブジェクトと同じインスタンスを返し、登録先の`stepListeners`が同じインスタンスを重複して保持しないためです。

この2点は推測であり、issueやPRの差分には直接の記載がありません。

なお、issueによると、5.2.xの`SimpleStepBuilder#registerAsStreamsAndListeners`は`StepListenerFactoryBean.isListener(...)`の単一分岐だったため、登録は1回だけでした。

## 対応方針

[PR [#5478](https://github.com/spring-projects/spring-batch/issues/5478)](https://github.com/spring-projects/spring-batch/pull/5478)の差分では、`ChunkOrientedStepBuilder`の`addAsStreamAndListener`を修正し、2つの独立した`if`を`if / else if`に変更しています。これにより、1つのオブジェクトがリスナーとして登録されるのは1回だけになります。

**修正前**

```java
if (itemHandler instanceof StepListener listener) {
    this.stepListeners.add(listener);
}
if (StepListenerFactoryBean.isListener(itemHandler)) {
    StepListener listener = StepListenerFactoryBean.getListener(itemHandler);
    this.stepListeners.add(listener);
}
```

**修正後**

```java
if (StepListenerFactoryBean.isListener(itemHandler)) {
    this.stepListeners.add(StepListenerFactoryBean.getListener(itemHandler));
}
else if (itemHandler instanceof StepListener listener) {
    this.stepListeners.add(listener);
}
```

`StepListenerFactoryBean.isListener`は、インターフェースのみの実装に対しても`true`を返します。そのため、先に評価するファクトリー側の分岐で、インターフェースとアノテーションの両方をカバーできます。`instanceof StepListener`はフォールバックとして残されています。

**追加されたテスト**

`ChunkOrientedStepTests`に、次の2件のリグレッションテストが追加されています。

| テスト | 確認内容 |
|---|---|
| `testListenerCallbacksFireOnceWhenProcessorImplementsListenerOnly` | インターフェースのみを実装したprocessorで、コールバックがアイテムごとに1回だけ呼ばれること |
| `testListenerCallbacksFireOnceWhenProcessorAlsoHasAnnotatedMethod` | `@BeforeStep`メソッドを併せ持つprocessorでも、インターフェースコールバックが1回だけ呼ばれること |

なお、テストで直接確認しているのは`ItemProcessor`のケースのみで、readerとwriterのテストは追加されていません。

**関連issue**

- [#5451](https://github.com/spring-projects/spring-batch/issues/5451): `ChunkOrientedStepBuilder#listener(Object)`で`@BeforeStep`／`@AfterStep`が無視される問題。同じクラスですが、別のコードパスです。
- [#2077](https://github.com/spring-projects/spring-batch/issues/2077)（BATCH-1493）: 手動登録によって同じ「2回登録され、2回呼び出される」症状が起きた問題。2.xで修正済みです。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 6.0.4（報告環境はSpring Boot 4.1.0、Java 17以上）。issueの報告時点では`main`ブランチにも存在していました。5.2.xからのリグレッションとされていますが、6.0.xのどのバージョンから発生していたかは、issueやPRの差分には記載がありません。
- **バグが発生したコミット**: issue本文とdiffに記載がなく特定できないため、リンクは掲載していません。
- **修正の対象バージョン**: マイルストーンは6.1.0-M2です。`for: backport-to-6.0.x`ラベルも付いていますが、6.0.xのどのバージョンに取り込まれるかは、issueやPRの差分には記載がありません。
