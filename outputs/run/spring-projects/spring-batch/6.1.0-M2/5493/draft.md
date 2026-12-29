## 課題概要

`ChunkOrientedStep` のスキャンモード中に `ChunkListener` が例外をスローすると、読み込んだアイテムが**書き込みもスキップ記録もされないまま消失**し、それでもステップは `COMPLETED` になるというバグです。完了扱いのステップはジョブを再起動しても再実行されないため、失われたアイテムは再起動では回復できません。

### 前提となる用語

- **スキャンモード**: フォールトトレラントなステップでチャンクの書き込みが失敗したとき、アイテムを1件ずつのチャンクにして書き込み直し、問題のあるアイテムを特定する動作です。
- **`Chunk<I>` と `Chunk<O>`**: `I` は読み込んだ入力アイテムの型、`O` は `ItemProcessor` で処理した後の出力アイテムの型です。`<String, Integer>` のステップなら、入力は `String`、出力は `Integer` です。
- **`ChunkListener` の契約**: `beforeChunk(Chunk<I>)` は「アイテムのチャンクを読み込んだ後、処理を開始する前に」呼び出される、と[リファレンスドキュメント](https://github.com/spring-projects/spring-batch/blob/main/spring-batch-docs/modules/ROOT/pages/step/chunk-oriented-processing/intercepting-execution.adoc)とjavadocに記載されています。

### 報告された3つの契約違反

| ドキュメント上の契約 | スキャンモードでの実際の動作 | 影響 |
|---|---|---|
| `beforeChunk` は処理前の入力チャンク（`Chunk<I>`）を受け取る | 処理済みアイテム（`O`）1件のチャンクを受け取る | `I` として扱うリスナーで `ClassCastException` が発生する |
| リスナーの例外はステップを終了させる | 例外が握りつぶされ、処理が続行される | アイテムが消失したまま `COMPLETED` になる |
| 並行ステップでは `ChunkListener` は呼び出されない | 並行ステップでもスキャン中は呼び出される | 想定外のコールバックが発生する |

同じ例外でも、通常経路とスキャン経路では結果が異なります。

| 経路 | リスナーが例外をスローした結果 |
|---|---|
| 通常経路 | ステップが `FAILED` になる（ドキュメントどおり） |
| スキャン経路 | 例外が握りつぶされ、ステップは `COMPLETED` になる |

### アイテムが消失する流れ

```plantuml
@startuml
participant "ChunkOrientedStep" as Step
participant "ItemWriter" as Writer
participant "ChunkTracker" as Tracker
participant "ChunkListener" as Listener

Step -> Writer : チャンクを書き込み
Writer --> Step : 例外（書き込み失敗）
note over Step : スキャンモードに入る

loop スキャン対象アイテムごと
  Step -> Tracker : pollNextScanItem()
  Tracker --> Step : 処理済みアイテム（O）\n※キューからは削除済み
  Step -> Listener : beforeChunk(Oのチャンク)
  Listener --> Step : ClassCastException
  note over Step
    例外を握りつぶす
    書き込みもスキップ記録もされず
    アイテムは破棄される
  end note
end

note over Step : COMPLETED で完了
@enduml
```

issueの再現テストは、`"1"`〜`"3"` の3件を `Integer` に変換し、2と3の書き込みを失敗させるものです。結果は次のとおりで、本来は正常に書き込めるはずの1も含めて全件が失われました。

```
readCount=3 writeCount=0 writeSkipCount=0 filterCount=0 exitStatus=COMPLETED
```

報告者は、`COMPLETED` のステップでは `readCount == writeCount + writeSkipCount + filterCount` が成り立つべきだとしています。上の結果では左辺が3、右辺が0です。

### 自分のバッチへの影響を確認するには

アイテムの消失は、次の3つがそろうと発生します。

1. `faultTolerant()` と寛容なスキップポリシーを設定した `ChunkOrientedStep` で、入力と出力の型が異なる
2. チャンクの書き込みに失敗し、スキャンモードに入る
3. 登録した `ChunkListener` が、受け取ったチャンクを `Chunk<I>` として扱う

`SkipListener` にも通知されないため、スキップのログだけを監視していても気づけません。条件に当てはまる場合は、完了済みステップの件数が上記の等式を満たすかを確認するとよいでしょう。

## 原因

直接の原因は、`ChunkOrientedStep` のスキャン処理にある次の3点です（行番号は報告時点の `main` のもの）。

1. **処理済みチャンクをリスナーに渡している**: `tracker.pollNextScanItem()` で取り出した処理済みアイテム（`O`）から単一アイテムのチャンクを作り、そのまま `beforeChunk` に渡しています（逐次は512行目、並行は425行目）。
2. **例外を握りつぶし、アイテムを戻さない**: スキャンループの汎用的なcatchがリスナーの例外まで捕捉します。アイテムは `LinkedList#poll` で `ChunkTracker` のキューから削除済みで、キューに戻す経路もないため、そのまま失われます。
3. **並行スキャン経路にもリスナー呼び出しがある**: 並行の通常経路では呼び出されませんが、並行のスキャン経路には呼び出しが入っています（425、428行目）。

また、型の取り違えを見逃した要因として、`CompositeChunkListener` が `beforeChunk(Chunk<I>)` ではなくraw型の `beforeChunk(Chunk)` を宣言していることが挙げられています（127行目）。raw型とは型引数を省略したジェネリック型のことで、コンパイラによる型引数のチェックが効かなくなります。そのため、`Chunk<O>` を渡してもコンパイルが通っていました。

## 対応方針

### issueで示された方針

**報告者の提案**

- スキャンの分岐（逐次・並行とも）から `beforeChunk` / `afterChunk` の呼び出しを削除する
- スキャンモードでも、通常経路と同様にリスナーの例外を伝播させ、ステップを終了させる
- `CompositeChunkListener` を型付きのシグネチャ（`beforeChunk(Chunk<I>)`、`afterChunk(Chunk<O>)`）に変更し、型の不一致をコンパイル時に検出できるようにする

**メンテナー（fmbenhassine）の見解**

- 報告された点はすべて妥当である
- 並行スキャン経路でのリスナー呼び出しは誤って導入されたもので、自身が修正する
- `CompositeChunkListener` が `beforeChunk`、`afterChunk`、`onChunkError` でrawの `Chunk` 型を宣言していることが、入力チャンクと出力チャンクの取り違えがコンパイルできてしまった原因だと考えている
- 修正は次のリリースに予定した

### issue本文とdiffの齟齬

**提供されたdiffは、このissueの修正内容とは一致しません。** diffの参照元は [PR #1](https://github.com/spring-projects/spring-batch/pull/1) で、確認できる範囲（diffは途中で切り詰められています）に `ChunkOrientedStep`、`ChunkListener`、`CompositeChunkListener` の変更はありません。

diffの中心は、XML設定のパーティションステップ内にステップをインラインで定義できるようにする、BATCH-1659という別件の変更です。

- `AbstractStepParser` に、`<partition>` 内の `<step>` 要素を解析する処理を追加
- `StepParserStepFactoryBean` で、`TaskExecutorPartitionHandler` に対象ステップを設定する処理を追加。あわせて `TaskExecutorPartitionHandler` 側のステップ必須チェックをコメントアウト
- `Step`、`BeanDefinitionUtils`、`CoreNamespaceHandler`、`SimpleJobOperator`、`StepListenerMetaData`、`Chunk`、`SubclassClassifier` の変更は、javadocや書式の修正のみ

したがって、報告者の提案がどこまで採用されたか（逐次スキャンでのコールバックの扱い、例外の伝播、型付きシグネチャへの変更）は、今回の入力からは確認できません。アップグレード時は、実際の修正コミットやリリースノートを確認してください。

### 関連する課題

同じ領域の別個の課題として、[#5490](https://github.com/spring-projects/spring-batch/issues/5490)（スキャン中にプロセッサーが再呼び出しされない）、[#5468](https://github.com/spring-projects/spring-batch/issues/5468)（`@OnChunkError` アノテーションの登録）、[#5466](https://github.com/spring-projects/spring-batch/issues/5466)（リスナーの重複呼び出し）が挙げられています。

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 6.1.0-SNAPSHOT（`main` の [9286ba16](https://github.com/spring-projects/spring-batch/commit/9286ba16) 時点）で再現が報告されています。`for: backport-to-6.0.x` ラベルが付いているため6.0.xにも影響すると推測されますが、最初に影響を受けたバージョンは入力からは特定できません。
- **バグが発生したコミット**: 報告者は、スキャンモードでのリスナー呼び出しが [05b24845](https://github.com/spring-projects/spring-batch/commit/05b24845)（2026年4月）で追加されたと指摘しています。例外を握りつぶす処理も同じコミットで入ったかどうかは不明です。
  - 参考: 「並行ステップでは呼び出されない」という記載は、それより前の [20eaa7bf](https://github.com/spring-projects/spring-batch/commit/20eaa7bf)（2026年1月）で意図的に追加されたものです。こちらはバグの混入元ではありません。
- **修正予定のマイルストーン**: 6.1.0-M2
