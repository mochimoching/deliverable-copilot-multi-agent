## 課題概要

[#5514](https://github.com/spring-projects/spring-batch/issues/5514) は、フロー定義（`on(...)` による遷移）がステップの `ExitStatus` を網羅していないジョブが失敗したあと、`JobFlowExecutor` が `StepExecution` をスレッドに残したままにし、**同じスレッドで後から実行されるジョブ**のメタデータを壊してしまうバグです。

**補足**
- `ThreadLocal`: スレッドごとに値を保持する仕組み。`static` にすると、`JobFlowExecutor` のインスタンスが違っても同じスレッド上では同じ保持領域を共有します。
- `abandonStepExecution()`: ジョブ実行がステップを実行する前に呼ばれ、前回の `StepExecution` の状態が `STOPPING` より大きければ `ABANDONED` に更新します。`ABANDONED` のステップは再実行されません（`SimpleStepHandler.shouldStart` が `false` を返す）。
- `SyncTaskExecutor`: ジョブを呼び出し元のスレッド上で同期実行する executor。報告者の環境では、`@Scheduled` を動かす共有スケジューラスレッド（9 スレッド）上でジョブが直接実行されていました。

### 発生する症状

| # | 事象 | 発生条件 | 影響 |
|---|------|----------|------|
| 1 | ジョブが自分自身を無効化する | 同じジョブを同一スレッドで再実行 | 前回の `StepExecution` が `ABANDONED` にされ、ステップが二度と実行されない。"Step already complete or not restartable, so no action to execute" がログに出て、フローは `FAILED` になる。1 ジョブ・1 スレッドで再現し、並行性は不要 |
| 2 | 無関係なジョブが破壊される | 別のジョブが同じスレッドで次に実行される | 最初のジョブの `StepExecution` が恒久的に `ABANDONED` になる。2 番目のジョブのフローが正しく定義されていても起きる |
| 3 | `OptimisticLockingFailureException` | スレッドプールで各スレッドが古いコピーを保持 | 自分が所有していない行の更新に失敗してジョブが失敗する。`ABANDONED` も `isGreaterThan(STOPPING)` を満たすため、更新が繰り返され、あるスレッドの更新で上がったバージョンと、他スレッドが保持するコピーのバージョンが食い違う |

報告者は本番で、フロー定義が不完全だった 1 つのジョブがサービス再起動まで動かなくなり、無関係な 3 つのジョブのスケジュール実行も停止したと述べています。

### 再現シナリオ（添付サンプルの結果）

| シナリオ | 内容 | 結果 |
|----------|------|------|
| 1 | 網羅されていない `ExitStatus` を持つジョブを再実行 | ステップは 1 回しか実行されない（期待は 2 回）。`ABANDONED` |
| 2 | 対照: `.from(step).on("*").fail()` を追加した同じジョブ | 2 回実行され、`FAILED` のまま |
| 3 | 無関係な `innocentJob` を同じスレッドで実行 | `leakingJob` のステップが `FAILED` → `ABANDONED` に変わる |
| 4 | 小さなスレッドプールで繰り返す | `OptimisticLockingFailureException`（version 4 に対し現在 5）が発生 |

シナリオ 2 との比較から、回復できるジョブと二度と動かないジョブの違いは、遷移の有無だけだと報告者は説明しています。

```plantuml
@startuml
title 遷移が一致しない場合の StepExecution のリーク
participant "スレッド T (共有)" as T
participant "JobFlowExecutor (static ThreadLocal)" as H
participant "SimpleFlow.resume" as F
participant "JobRepository" as R

== ジョブ A の実行 (ExitStatus=FAILED、対応する遷移なし) ==
T -> F : resume()
F -> H : step 実行 → StepExecution(A) を保持
F -> F : nextState() が例外 (Next state not found)
note right of F : nextState は try の外のため\nclose() が呼ばれない
F --> T : FlowExecutionException
note over H : StepExecution(A) が T に残る

== 同じスレッド T でジョブ B (またはジョブ A の再実行) ==
T -> F : resume()
F -> H : abandonStepExecution()
H -> R : StepExecution(A) を ABANDONED に更新
note right of R : 他ジョブの行を更新\n(古いバージョンなら OptimisticLockingFailureException)
@enduml
```

## 原因

原因は次の 2 点です。

1. `JobFlowExecutor` の `stepExecutionHolder` が `private static final ThreadLocal<StepExecution>` だった。ジョブ実行ごとに作られる `JobFlowExecutor` なのに、保持領域が JVM 全体で共有され、同一スレッド上のすべての `JobFlowExecutor` から前のジョブの `StepExecution` が見える。
2. `SimpleFlow.resume` で、`nextState(...)` が保護された `try` の外にあった。`close()` は 2 つの `catch` ブロックとループ後でしか呼ばれないため、遷移が見つからず `nextState` が例外をスローすると `close()` が呼ばれず、ホルダーがクリアされない。`FlowJob.doExecute` も `finally` を持たないため、他にクリアする箇所がない。

コメント 3 で、メンテナーの fmbenhassine は、これが 74975c506 でのリグレッションのようだと述べています。このコミットの変更内容は入力にないため、上記の原因との対応は不明です。

## 対応方針

issue は有効なバグとして認められ、マイルストーン 6.1.0-RC1 で修正されます。ラベルには `for: backport-to-6.0.x` があります。修正は、issue のコメントで取り組みを表明した jjj-n による [PR #5528](https://github.com/spring-projects/spring-batch/pull/5528) の diff に基づきます。

### 変更内容（diff の解析）

| ファイル | 変更 | 目的 |
|----------|------|------|
| `JobFlowExecutor` | `stepExecutionHolder` から `static` を削除 | `JobFlowExecutor` インスタンスごと（＝ジョブ実行ごと）に `StepExecution` を分離し、他ジョブへ見えないようにする |
| `SimpleFlow` | `resume` で、`Completed state=...` のデバッグログと `nextState(...)` の呼び出しを `try` ブロック内へ移動 | `nextState` が例外をスローしても `catch` 内の `executor.close(...)` が実行され、ホルダーがクリアされる |
| `FlowJobFailureTests` | テストを 4 件追加（ヘルパー `failingFlow()` / `failingStep()` を追加し、`jobRepository` をフィールド化、import を整理） | 下記 |

追加テスト:
- `testUnmatchedTransitionDoesNotAffectOtherJob`: 遷移なしで失敗したジョブのあとに別ジョブを実行しても、最初のジョブの `StepExecution` が `FAILED` のまま、バージョンも不変であること。
- `testUnmatchedTransitionDoesNotPreventRestart`: 再起動時にステップが再度実行され（`StepExecution` が 2 件）、`ABANDONED` にならず `FAILED` であること。
- `testUnmatchedTransitionClosesExecutor`: `Next state not found` の `FlowExecutionException` 後に、executor の `getStepExecution()` が `null` であること。
- `testExecutorsKeepSeparateStepExecutions`: 別の executor の `close()` が、他の executor が保持する `StepExecution` に影響しないこと。

### issue と diff の整合性

- issue は (a) `static` の除去と (b) `nextState` の保護ブロック内への移動、または `finally` でのクリアを提案し、両方とも個別に行う価値があるとしていました。diff は (a) と (b) の「`try` 内への移動」の両方を実施しており、`finally` 方式は採用していません。この違いは issue 自身が許容した代替案の範囲内で、矛盾ではありません。
- 症状 3（`OptimisticLockingFailureException`）を直接再現するテストは diff にありません。`static` の除去により、スレッド間でコピーが共有される構造自体がなくなるため、症状 3 も防げると推測されます（これは diff からの推測で、確認はしていません）。
- それ以外に、issue 本文と diff の内容に齟齬は確認されませんでした。
- 6.0.x へのバックポートについては、ラベルからの情報のみです。どの 6.0.x バージョンに入るか、PR のマージ状況は入力にはありません。

### 利用者への影響（推測を含む）
- フロー定義でステップの `ExitStatus`（`FAILED` など）に対応する遷移が抜けているジョブは、引き続き `Next state not found` で失敗します。これは文書化された動作で、変更はありません。変わるのは、その失敗が他のジョブや再実行に波及しなくなる点です。
- 修正前に、共有スレッドのジョブが「ステップが実行されない」「原因不明の楽観的ロック例外」で止まった経験がある場合は、この問題が原因だった可能性があります。

## バグの発生タイミング

- 報告者が問題に遭遇したバージョン: Spring Batch 6.0.3（本番）。サンプルは 6.0.4 で実行しています。`JobFlowExecutor` と `SimpleFlow` の該当コードは 6.0.3 / 6.0.4 / 2026-09-01 時点の `main` で変わっていません。
- バグが入ったコミット: コメント 3 によれば 74975c506 でのリグレッションです。入力にはコミットへのリンクもそのコミットが含まれるバージョンも記載がないため、リンクとバージョンは不明です。
- 修正マイルストーン: 6.1.0-RC1（`for: backport-to-6.0.x` ラベルあり）。
- 関連 issue: 最も近い既存の報告として [#1826](https://github.com/spring-projects/spring-batch/issues/1826) がありますが、`AbstractStep.execute` のコミット失敗パスで、メカニズムは異なります。
- 添付の再現サンプル: [spring-batch-mcve.zip](https://github.com/user-attachments/files/31704971/spring-batch-mcve.zip)（コメント 1 の更新版）
