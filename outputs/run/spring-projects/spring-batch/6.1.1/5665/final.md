*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:37:32に生成されました。*

# afterChunkまたはafterWriteがチャンクのトランザクションをrollback-onlyのままにした場合にステップが完了してしまう

## 課題概要

チャンク指向ステップのリスナーが、チャンクのトランザクションをrollback-onlyにしたまま正常にリターンすると、**チャンクの書き込みはロールバックされたのに、ステップが`COMPLETED`で終わる**というバグです（[#5665](https://github.com/spring-projects/spring-batch/issues/5665)）。rollback-onlyは、トランザクションに付く「コミット不可、ロールバックのみ可」という印です。内側の処理が失敗すると、例外をcatchしても印は残ります。

失敗として通知されず、スキップ件数にも計上されないため、データの欠落に気づきにくい点が問題です。

対象は、チャンクのトランザクション内で呼び出される次の2つのリスナーメソッドです。

- `ItemWriteListener#afterWrite`
- `ChunkListener#afterChunk`

**起こりやすい例**: `afterChunk`でSpring Data JPAリポジトリを使って監査行を保存し、保存に失敗したときの例外をリスナー内でcatchしているケースです。リポジトリのメソッドはデフォルトでトランザクショナルなので、チャンクのトランザクションに参加します。リスナーが例外を処理したつもりでも、トランザクションはコミットできない状態になっています。

**用語の補足**

- **`REQUIRES_NEW`**: 既存のトランザクションに参加せず、独立した新しいトランザクションで処理を実行する伝播設定です。
- **スキャン**: スキップ可能な書き込み失敗が起きた後、チャンク内のアイテムを1件ずつ処理し直し、問題のあるアイテムを特定する動作です。

### 発生時の結果

アイテムが1、2、3、4、チャンクサイズが2で、最初のチャンクでのみ発生した場合の結果は次のとおりです。

| 対象 | ステータス | 残る行 | 読み取り件数 | 書き込み件数 | コミット件数 | ロールバック件数 |
|---|---|---|---|---|---|---|
| 6.0.6 / 6.1.0-RC1 | `COMPLETED` | 3、4 | 4 | 4 | 2 | 0 |
| main `899ccc33e` | `COMPLETED` | 3、4 | 4 | 2 | 1 | 1 |

どちらもアイテム1と2が失われています。特に6.0.6と6.1.0-RC1では、件数上は4件すべてが書き込まれたように見えるため、ステップの実行結果からは欠落を判別できません。mainでは書き込み件数が読み取り件数より少なく、ロールバック件数も1になるため、件数を比べれば気づける可能性があります。6.0.6と6.1.0-RC1では件数に表れないため、出力先のデータと照合する必要があります。

期待される動作は、ステップが失敗し、再起動すると1、2、3、4が書き込まれることです。

### 修正前の処理の流れ（main `899ccc33e`、`afterChunk`の例）

```plantuml
@startuml
participant "ChunkOrientedStep" as Step
participant "トランザクション" as Tx
participant "ItemWriter" as Writer
participant "ChunkListener" as Listener

Step -> Tx : 開始
activate Tx
Step -> Writer : チャンク（1, 2）を書き込む
Writer --> Step : 正常終了
Step -> Tx : rollback-onlyか確認（既存のチェック）
Tx --> Step : いいえ
Step -> Listener : afterChunk
Listener -> Tx : 参加した処理が失敗し、rollback-onlyになる
Listener -> Listener : 例外をcatch
Listener --> Step : 正常にリターン
note over Step, Tx : ここで再確認していなかった
Step -> Tx : トランザクションを終了
Tx --> Step : ロールバック（1, 2は失われる）
deactivate Tx
Step -> Step : 次のチャンク（3, 4）は正常にコミット
Step -> Step : COMPLETEDで終了
@enduml
```

### 発生範囲

issueでは、次の場合にも同じ問題が起こると報告されています。

- `afterWrite`で発生した場合
- フォールトトレラントではないステップの場合
- 並行ステップ（`taskExecutor`を設定し、アイテムを複数スレッドで処理するステップ）の場合（`afterWrite`）
- 中間または最後のチャンクで発生した場合
- スキャン中のアイテムで発生した場合（そのアイテムが失われる）

## 原因

rollback-onlyを確認するタイミングが、リスナーの呼び出しより前だったためです。

[#5509](https://github.com/spring-projects/spring-batch/issues/5509)以降、書き込み後にトランザクションがrollback-onlyになっているチャンクは、ステップを失敗させるようになりました。しかし、このチェックは`afterWrite`と`afterChunk`より前に実行されます。両リスナーは同じトランザクション内で呼び出されるので、チェックを通過した後にリスナーが付けたrollback-onlyは検知できませんでした。

なお、非推奨の`chunk(int, PlatformTransactionManager)`で構築したステップは、この修正の前から、`afterWrite`で同じことが起きると`UnexpectedRollbackException`で失敗します。そのため、`afterWrite`については、データが欠落したまま`COMPLETED`になる問題は起きません。

## 対応方針

修正のPRは[#5666](https://github.com/spring-projects/spring-batch/pull/5666)です。`ChunkOrientedStep`に、**リスナー呼び出しの後でrollback-onlyを再確認する処理**を追加しました。該当する場合は`SilentlyRolledBackException`をスローし、ステップを失敗させます。

通常のチャンク処理とスキャン処理のそれぞれで、`afterWrite`の後と`afterChunk`の後に再確認します。

例外メッセージには、原因が`ItemWriteListener`と`ChunkListener`のどちらなのかが示されるため、調査の手がかりになります。通常処理のメッセージ例は次のとおりです。

- `An ItemWriteListener marked the chunk transaction rollback-only after the chunk was written`
- `A ChunkListener marked the chunk transaction rollback-only after the chunk was written`

追加された統合テストでは、次の動作が確認されています。

- ジョブが`FAILED`になり、記録される書き込み件数が、実際にコミットされた件数と一致する
- 再起動するとジョブが`COMPLETED`になり、ロールバックされたアイテムも書き込まれる（スキャンのテストで、書き込めないアイテムとして用意されたものを除く）

### 業務への影響

- **アップグレード後に失敗し始めるジョブがあり得ます。** `ItemWriteListener#afterWrite`または`ChunkListener#afterChunk`の中で、チャンクのトランザクションに参加するDB処理（`@Transactional`メソッドやSpring Data JPAリポジトリの呼び出しなど）を行い、その例外をcatchしているジョブは確認が必要です。この修正によって失敗するようになった場合、以前のバージョンではデータの欠落が見過ごされていた可能性があります。
- **リスナー内のトランザクショナルな処理を動作させるための修正ではありません。** `ItemWriteListener`のJavadocでは、そこでトランザクショナルな処理を行わないことが推奨されています。監査ログの保存などが必要な場合は、`REQUIRES_NEW`を使えばこの問題を回避できます。ただし、独立してコミットされるため、後でチャンクがロールバックされても監査ログは残ります。
- **再起動時に書き込みが重複する場合があります。** 一方、ライター側で`REQUIRES_NEW`を使っている場合は、チャンクのトランザクション外でコミットした書き込みが、再起動時に繰り返されます。これは、リスナーが例外をスローした場合の既存の動作と同じです。

### issue本文とdiffの整合性

リスナーがrollback-onlyにした場合にステップを失敗させるという方針は一致しており、明確な齟齬はありません。

ただし、並行ステップについてissueが挙げているのは`afterWrite`のみです。diffにも、並行ステップの`afterChunk`を対象とすることが明らかなチェックやテストは見当たりません。この場合の動作は、入力情報からは判断できません。

## バグの発生タイミング

- **再現が確認されたバージョン**: Spring Batch 6.0.6、6.1.0-RC1、およびmainの[`899ccc33e`](https://github.com/spring-projects/spring-batch/commit/899ccc33e)
  - 最初に発生したバージョンは、入力情報からは特定できません。
- **バグが発生したコミット**: 入力情報からは特定できません。上記の`899ccc33e`は再現を確認したコミットであり、バグが混入したコミットとは限りません。
- **修正のマイルストーン**: 6.1.1
  - `for: backport-to-6.0.x`ラベルが付いていますが、6.0.xへのバックポートの実施状況は入力情報からは確認できません。
