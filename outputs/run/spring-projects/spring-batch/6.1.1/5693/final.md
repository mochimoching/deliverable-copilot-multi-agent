*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 12:00:17に生成されました。*

# MongoDBからジョブ実行を再読み込みするとステップ実行が二重に列挙される

## 課題概要

MongoDBのジョブリポジトリでジョブ実行を再読み込みすると、**各ステップ実行が2回ずつ返される**バグです（[#5693](https://github.com/spring-projects/spring-batch/issues/5693)、マイルストーン 6.1.1）。

影響を受けるのは、MongoDBのジョブリポジトリを6.0系・6.1.0で使っている場合です（6.0.6と6.1.0で確認）。JDBCのジョブリポジトリは、もともとステップ実行をコレクションに相当するテーブルからのみ取得するため対象外です。

MongoDBのジョブリポジトリでは、ステップ実行の情報が次の2か所に保存されています。再読み込み時に、この両方からステップが取り込まれていました。

| 保存場所 | 位置づけ | 古いコピーが残った場合の例 |
|---|---|---|
| ジョブドキュメントに埋め込まれた`stepExecutions`配列 | ジョブ実行を保存した時点のコピー。古くなっている場合がある | `STARTING`、読み込み件数0 |
| ステップ実行のコレクション | ステップ実行を個別に保存する場所。修正後はここだけが取得元になる | `COMPLETED`、読み込み件数5 |

### 業務への影響

- **ステップが重複して見える**: 2ステップのジョブを`JobRepository#getJobExecution`で読み込むと、ステップ実行が4つ返されます。ステップ実行を集計する監視や後処理があれば、件数や状態を誤る可能性があります（この点は推測です）。
- **埋め込み配列が増え続ける**: 再読み込みしたジョブ実行を保存すると、両方のコピーが書き戻されます。2ステップのジョブで再読み込みと保存を繰り返すと、4、6、8、10と増えます。
- **リカバリで正しい結果が上書きされうる**: `JobOperator#recover`にも古いコピーが渡り、先に処理されます。コレクション側が`COMPLETED`・読み込み件数5になっている状態を、手作業で作って検証しています。そこで`recover`を実行すると、そのステップは`FAILED`・読み込み件数0で保存し直されました。完了済みのステップが、再始動時に再実行されるおそれがあります（推測です）。

> **補足**: `JobOperator#recover`は、異常終了などで実行中のまま残ったジョブ実行を、再始動できるように失敗状態へ整える操作です。

### 修正前の流れ（2ステップのジョブの場合）

```plantuml
@startuml
participant "利用側" as Client
participant "JobRepository" as Repo
participant "JobExecutionConverter" as Conv
database "ジョブドキュメント\n(埋め込みstepExecutions)" as JobDoc
database "ステップ実行の\nコレクション" as StepCol

Client -> Repo : getJobExecution(id)
Repo -> JobDoc : ジョブ実行を読み込む
JobDoc --> Repo : 埋め込み配列を含むドキュメント
Repo -> Conv : toJobExecution
Conv --> Repo : 埋め込み配列の2件をコピー済み
note right of Conv : 修正後はここでコピーしない
Repo -> StepCol : ステップ実行を読み込む
StepCol --> Repo : 2件
Repo --> Client : 計4件のステップ実行
Client -> Repo : update(jobExecution)
Repo -> JobDoc : 4件を埋め込み配列に書き戻す
note over JobDoc : 次の再読み込みでは 4 + 2 = 6件
@enduml
```

※ 処理の流れを簡略化した図です。

## 原因

直接の原因は、`JobExecutionConverter#toJobExecution`（MongoDBから読み込んだジョブドキュメントを、`JobExecution`オブジェクトに変換する内部クラス）が埋め込み配列のステップ実行をジョブ実行にコピーし、そこへコレクションから取得したステップ実行も加わることです。

この二重の取り込みは、以前は表面化していませんでした。コミット[90d895955](https://github.com/spring-projects/spring-batch/commit/90d895955)より前の`JobExecution#addStepExecutions`は、等しいステップ実行を**置き換えて**いたため、後から来るコレクション側のコピーが埋め込み側を上書きしていました。このコミット以降は**追加**する動作になり、両方が残るようになりました。

## 対応方針

[PR [#5694](https://github.com/spring-projects/spring-batch/issues/5694)](https://github.com/spring-projects/spring-batch/pull/5694)で、ステップ実行の取得元をコレクションに一本化しています。`addStepExecutions`の置き換え動作を復活させる修正ではありません。

### 修正内容

`JobExecutionConverter`の`toJobExecution`から、埋め込み配列を変換して`addStepExecutions`に渡す処理を削除しました。これにより、JDBCのジョブリポジトリと同様に、ステップ実行はコレクションからのみ取得されます。

ただし、埋め込み配列は廃止されておらず、ジョブ実行の保存時には引き続き書き込まれます。

### 追加されたテスト

`MongoDBJobRepositoryIntegrationTests`で、次の点を検証しています。

- 2ステップのジョブを再読み込みすると、step1とstep2が1回ずつ返る
- ステータスと読み込み件数が、コレクション側の値（`COMPLETED`、5件）になる
- `getJobExecutions`、`getLastJobExecution`、`findRunningJobExecutions`でも、ステップが重複しない
- 再読み込みと保存を4回繰り返しても、返る件数は2のままで、埋め込み配列も2件を超えない

### アップグレード時の注意点

次の方法で得たジョブ実行は、埋め込まれたコピーを保持しなくなり、**ステップ実行を含まなくなります**（JDBCと同じ動作です）。

- `JobRepository#getStepExecution(long)`、`JobRepository#getLastStepExecution`で取得したステップの親ジョブ実行
- 非推奨の`JobRepository#findJobExecutions(JobInstance)`で取得したジョブ実行

これらを`JobRepository#deleteJobExecution`、`JobOperator#recover`、`JobOperator#stop`に渡すと、呼び出し先からステップが見えません。たとえば`JobRepository#deleteJobExecution`では、ステップのドキュメントが削除されずに残ります。なお、最後にジョブ実行を保存した時点で埋め込み配列にステップが入っていなかった場合は、修正前でも同じことが起こります。

MongoDBでこれらを組み合わせているコードがあれば、`JobRepository#getJobExecution`で取得し直したジョブ実行を渡すのが安全と考えられます（修正内容からの推測です）。

すでに重複が蓄積した埋め込み配列の扱いについては、issue本文に記載はありませんが、修正後は埋め込み配列を読み込まないため、重複が残っていても再読み込み結果には影響しないと考えられます（diffからの推測です）。

### issue本文とdiffの整合性

修正内容について、issue本文とdiffの間に齟齬は見つかりませんでした。ただし、次の点はdiffだけでは確認できず、issue本文やコード内コメントの説明に基づいています。

- コレクションからステップ実行を取得する処理と、埋め込み配列を保存する処理の実装
- `recover`、`stop`、`deleteJobExecution`の動作（直接検証するテストはdiffに含まれていません）

## バグの発生タイミング

- **バグが発生したSpring Batchのバージョン**: 6.0で始まったとされ、6.0.6と6.1.0で確認されています（いずれもMongoDB 8）。5.2.6では各ステップが1回ずつ返され、発生しません。
- **バグが発生したコミット**: [90d895955](https://github.com/spring-projects/spring-batch/commit/90d895955)（`JobExecution#addStepExecutions`の動作が、置き換えから追加に変わったコミット）

修正はマイルストーン6.1.1に含まれます。`for: backport-to-6.0.x`ラベルが付いているため6.0.x系へのバックポートも対象とされていますが、修正が入る具体的なバージョンは記載されていません。
