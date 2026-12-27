*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:01:38に生成されました。*

# リモートチャンキングのマネージャーステップで書き込み件数が2倍になる (ChunkMessageChannelItemWriter)

## 課題概要

リモートチャンキングのマネージャーステップで、ステップ実行の書き込み件数（`writeCount`）が、実際に書き込まれたアイテム数の2倍になるバグです（[#5606](https://github.com/spring-projects/spring-batch/issues/5606)）。

issue の再現例では、すべてのアイテムがワーカーによって1回だけ書き込まれ、ステップも `COMPLETED` で終了しています。**データが二重に書き込まれるのではなく、記録される件数だけが誤っている**という問題です。

**用語の補足**

- **リモートチャンキング**: アイテムの読み込みをマネージャーステップが行い、チャンク（アイテムのまとまり）をメッセージで別プロセスなどのワーカーに送って、処理と書き込みを任せる方式です。
- **`ChunkMessageChannelItemWriter`**: マネージャー側のアイテムライターです。自分ではデータを書き込まず、チャンクをワーカーに送信し、ワーカーからの応答を受け取ります。
- **`StepContribution`**: 読み込み・書き込み・スキップなどの件数を一時的にためておくオブジェクトです。`stepExecution.apply(contribution)` を呼ぶと、その件数が `StepExecution` に加算されます。

**再現結果**（`main` で `RemoteChunkingManagerBuilder` を使用した場合）

| アイテム数 | チャンクサイズ | `readCount` | 期待される `writeCount` | 実際の `writeCount` |
|---|---|---|---|---|
| 5 | 2 | 5 | 5 | **10** |
| 9 | 2 | 9 | 9 | **18** |
| 9 | 3 | 9 | 9 | **18** |

**影響を受けるマネージャーステップ**

- `RemoteChunkingManagerBuilder`（6.1 で追加）で作成した `ChunkOrientedStep`（6.1.0-SNAPSHOT で再現）
- `RemoteChunkingManagerStepBuilder` で作成した `TaskletStep`（6.0.6-SNAPSHOT で再現）
- アイテムライターとして `ChunkMessageChannelItemWriter` を手動で組み込んだ `ChunkOrientedStep`（6.0.6-SNAPSHOT で再現）

**業務への影響**（issue に記載はなく、一般的な利用例からの補足です）

`writeCount` を監視、入出力件数の突合、実行結果のレポートなどに使っている場合、正常終了したジョブでも「読み込み5件、書き込み10件」のように見え、不一致として誤検知される可能性があります。

## 原因

同じアイテムに対して、書き込み件数がマネージャー側で2回加算されることが原因です。

1. **チャンクの送信直後**: マネージャーステップは、`ChunkMessageChannelItemWriter#write` が戻るとすぐに書き込み件数を加算します。この時点では、チャンクはワーカーに送信されただけです。加算を行うクラスはステップの種類によって異なります。
   - `ChunkOrientedStep` の場合: 自身がチャンクサイズの分だけ加算（`contribution.incrementWriteCount(chunk.size())`）
   - `RemoteChunkingManagerStepBuilder` で作成した `TaskletStep` の場合: `FaultTolerantChunkProcessor`（スキップやリトライに対応したチャンク処理用の内部クラス）がライターに渡したアイテムの数だけ加算
2. **ステップの終了時**: `ChunkMessageChannelItemWriter#afterStep` が、ワーカーから返された `StepContribution`（以下、contribution）を `stepExecution.apply(contribution)` で適用します。ここにはワーカーが実際に書き込んだ件数が入っているため、同じアイテムの分がもう一度加算されます。

5アイテム、チャンクサイズ2の場合の流れは次のとおりです（説明のため簡略化しています）。

```plantuml
@startuml
participant "マネージャーステップ" as Manager
participant "ChunkMessageChannelItemWriter" as Writer
participant "ワーカー" as Worker
participant "StepExecution" as SE

loop チャンクごと（2件、2件、1件）
  Manager -> Writer : write(chunk)
  Writer -> Worker : チャンクを送信
  Writer --> Manager : 戻る（送信しただけ）
  Manager -> SE : 書き込み件数を加算
end
note over SE : 1回目の加算\nwriteCount = 5

Worker -> Worker : アイテムを書き込む
Worker --> Writer : contribution を返す（2 + 2 + 1）

Manager -> Writer : afterStep(stepExecution)
loop ワーカーの contribution ごと
  Writer -> SE : apply(contribution)
end
note over SE : 2回目の加算（重複）\nwriteCount = 10
@enduml
```

## 対応方針

**書き込み件数には、ワーカーから返された件数だけを使う**方針です。マネージャー側の件数は「送信した件数」にすぎないため、ワーカーの結果を適用する前に破棄します。issue では、同じ状況にすでに対処している `ChunkTaskExecutorItemWriter` と同様の方法として提案されています。

**修正内容**（[コミット dc65645d101f](https://github.com/spring-projects/spring-batch/commit/dc65645d101f3b1616d109db3bdda137dba07680)）

`ChunkMessageChannelItemWriter` の `afterStep` に、ワーカーの contribution を適用する直前で `writeCount` と `writeSkipCount` を 0 に戻す処理が追加されました。

```java
stepExecution.setWriteCount(0);
stepExecution.setWriteSkipCount(0);
for (StepContribution contribution : getStepContributions()) {
	stepExecution.apply(contribution);
}
```

5アイテムの例では、`afterStep` で 5 をいったん 0 に戻してからワーカーの 5 件を加算するため、最終値は 5 になります。

テスト面では、既存の `testVanillaIteration` に、`writeCount` が実際の書き込み件数と同じ 6 になることの検証が追加されました。

**issue 本文と diff の差分**

- 基本方針は一致していますが、issue が言及しているのは書き込み件数のリセットだけです。diff では、書き込み時のスキップ件数である `writeSkipCount` もリセットしています。issue と修正コミットには、その理由の記載がありません。修正後は `writeSkipCount` もマネージャー側の値を破棄し、ワーカーから返された件数の合計になります。
- 補足として、issue は、失敗したチャンクや部分的に処理されたチャンクの件数もワーカーが実際に書き込んだ内容を反映すべきだとしています。ただし、この点を直接検証するテストは diff に含まれていません。

**アップグレード時の注意**

修正前のバージョンを使い続ける場合は、`writeCount` だけで二重書き込みと判断せず、書き込み先の実件数と照合してください。修正版では `writeCount` が実際の書き込み件数になります。2倍の値を前提に、件数を半分にする補正や監視のしきい値調整を行っている場合は、見直しが必要です。また、修正前に記録された実行履歴と件数を比較する際は、過去の値が2倍になっている可能性に注意してください。

## バグの発生タイミング

- **発生が確認された Spring Batch のバージョン**:
  - 6.1.0-SNAPSHOT（`main`）
  - 6.0.6-SNAPSHOT（`6.0.x`）
  - 6.0 より前のバージョンは、issue で「確認していない」とされており、影響の有無は不明です。
- **バグが発生したコミット**: issue と修正コミットからは特定できません。
- **修正コミット（参考）**: [dc65645d101f](https://github.com/spring-projects/spring-batch/commit/dc65645d101f3b1616d109db3bdda137dba07680)
- **修正対象のマイルストーン**: 6.1.0。`6.0.x` に修正が取り込まれたかどうかは、issue と修正コミットからは確認できません。
