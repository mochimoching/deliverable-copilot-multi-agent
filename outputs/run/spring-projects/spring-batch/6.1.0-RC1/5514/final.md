*このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.5)によって2026年12月27日に生成されました。*

## 課題概要

[#5514](https://github.com/spring-projects/spring-batch/issues/5514) は、`on(...)` による遷移が `ExitStatus` を網羅していないジョブが失敗すると、`JobFlowExecutor` がそのスレッドに `StepExecution` を残すバグです。同じスレッドで次に動いたジョブが、残った `StepExecution` を `ABANDONED` に更新し、メタデータを壊します。

`abandonStepExecution()` は、ジョブがステップを実行する前に呼ばれ、前回失敗した `StepExecution` を `ABANDONED`（放棄済み。再実行されない状態）にして再実行を止める処理です。報告者の環境では、`@Scheduled` を動かす共有スケジューラスレッド（9 スレッド）上でジョブが直接実行されていました。

### 発生する症状

| # | 事象 | 発生条件 | 影響 |
|---|------|----------|------|
| 1 | 再実行しても動かなくなる | 同じジョブを同一スレッドで再実行 | 前回の `StepExecution` が `ABANDONED` にされ、ステップが二度と実行されない。"Step already complete or not restartable, so no action to execute" がログに出て、フローは `FAILED` になる。1 ジョブ・1 スレッドで再現し、並行性は不要 |
| 2 | 無関係なジョブが壊される | 別のジョブが同じスレッドで次に実行される | 最初のジョブの `StepExecution` が元に戻らない形で `ABANDONED` になる。2 番目のジョブのフローが正しく定義されていても起きる |
| 3 | `OptimisticLockingFailureException` | スレッドプールで各スレッドが古いコピーを保持 | 別スレッドが同じ `StepExecution` の古いコピーを持っている。そのコピーで `ABANDONED` への更新を試みると、DB 上のバージョンと合わない。結果として `OptimisticLockingFailureException` が出てジョブが失敗する |

報告者は本番で、フロー定義が不完全だった 1 つのジョブがサービス再起動まで動かなくなり、無関係な 3 つのジョブのスケジュール実行も停止したと述べています。

### 再現シナリオ（添付サンプルの結果）

- 網羅されていない `ExitStatus` を持つジョブを再実行すると、ステップは 1 回しか実行されず（期待は 2 回）、`ABANDONED` になります。
- 同じジョブに `.from(step).on("*").fail()` を追加すると、2 回実行され、`FAILED` のままになります。回復できるジョブと動かなくなるジョブの違いは遷移の有無だけだと、報告者は説明しています。
- 無関係な `innocentJob` を同じスレッドで実行すると、`leakingJob` のステップが `FAILED` から `ABANDONED` に変わります。小さなスレッドプールで繰り返すと、`OptimisticLockingFailureException`（version 4 に対し現在 5）が発生します。

## 原因

原因は次の 2 点です。

1. `JobFlowExecutor` の `stepExecutionHolder`（`StepExecution` を保持する `ThreadLocal`）が `private static final` だった。ジョブ実行ごとに作られる `JobFlowExecutor` なのに保持領域が JVM 全体で共有され、同一スレッド上のすべての `JobFlowExecutor` から前のジョブの `StepExecution` が見える。
2. `SimpleFlow.resume` で `nextState(...)` が `try` の外にあった。遷移が見つからず `nextState(...)` が例外を投げると `close()` が呼ばれず、`stepExecutionHolder` が空にならない。`FlowJob.doExecute` にも `finally` がなく、他にクリアする箇所がない。

## 対応方針

issue は有効なバグとして認められ、マイルストーン 6.1.0-RC1 で修正されます。ラベルには `for: backport-to-6.0.x` があります。修正は、issue のコメントで取り組みを表明した jjj-n による [PR [#5528](https://github.com/spring-projects/spring-batch/issues/5528)](https://github.com/spring-projects/spring-batch/pull/5528) の diff に基づきます。

### 変更内容

| ファイル | 変更 | 目的 |
|----------|------|------|
| `JobFlowExecutor` | `stepExecutionHolder` から `static` を削除 | ジョブ実行ごとに `StepExecution` を分離し、他ジョブへ見えないようにする |
| `SimpleFlow` | `resume` で `nextState(...)` の呼び出し（と直前のデバッグログ）を `try` ブロック内へ移動 | `nextState(...)` が例外を投げても `executor.close(...)` が実行され、`stepExecutionHolder` がクリアされる |

テストでは、遷移なしで失敗したジョブが、他のジョブや再実行に影響しないことを検証しています。

### issue と diff の整合性

issue が挙げた修正案のうち、`finally` でクリアする方式は採られていません（`try` 内への移動で対応）。また、症状 3（`OptimisticLockingFailureException`）を直接再現する専用テストはありません。

### 利用者への影響

- **該当確認**: `on(...)` による遷移で、`FAILED` を含む `ExitStatus` を網羅していないジョブが対象です。そのようなジョブは、修正後も `Next state not found` で失敗します（文書化された動作で変更なし）。変わるのは、その失敗が他のジョブや再実行に波及しなくなる点です。共有スレッドのジョブが「ステップが実行されない」「原因不明の楽観的ロック例外」で止まった経験があれば、この問題が原因の可能性があります。
- **暫定対応**: 修正リリースまでは、`.from(step).on("*").fail()` のように全 `ExitStatus` を受ける遷移を追加します。これはシナリオ 2 で動作が確認されています。
- **バージョン**: 6.0.x のどのバージョンに修正が入るかは、入力に記載がありません。修正版へ上げる際は、リリースノートで [#5514](https://github.com/spring-projects/spring-batch/issues/5514) の修正が含まれることと、PR のマージ状況を確認してください。

## バグの発生タイミング

- 報告者が問題に遭遇したバージョン: Spring Batch 6.0.3（本番）。サンプルは 6.0.4 で実行しています。`JobFlowExecutor` と `SimpleFlow` の該当コードは 6.0.3 / 6.0.4 / 2026-09-01 時点の `main` で変わっていません。
- バグが入ったコミット: メンテナーの fmbenhassine がコメント 3 で、74975c506 でのリグレッションのようだと述べています。入力にはコミットへのリンクも、そのコミットが含まれるバージョンも、変更内容も記載がないため、不明です。
- 修正マイルストーン: 6.1.0-RC1（`for: backport-to-6.0.x` ラベルあり）。
- 関連 issue: 最も近い既存の報告として [#1826](https://github.com/spring-projects/spring-batch/issues/1826) がありますが、`AbstractStep.execute` のコミット失敗パスで、メカニズムは異なります。
- 添付の再現サンプル: [spring-batch-mcve.zip](https://github.com/user-attachments/files/31704971/spring-batch-mcve.zip)（コメント 1 の更新版）
