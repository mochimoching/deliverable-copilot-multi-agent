*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:06:37に生成されました）*

# SimpleJobOperator.restart(JobExecution)が実際の失敗理由を「job execution already running」という誤解を招くメッセージで隠してしまう

**Issue番号**: #5439
**状態**: closed | **作成者**: kyungrae | **作成日**: 2026-06-23
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5439

## 内容

### 概要

`SimpleJobOperator.restart(JobExecution)`は、`run(...)`がスローするすべての例外を、メッセージが「job execution already running」にハードコードされた`JobRestartException`でラップしており、ジョブを再起動できなかった実際の正確な理由を破棄しています。

### 詳細

`TaskExecutorJobLauncher.createJobExecution(...)`は、再起動できない条件に対して、すでに具体的で正確な例外をスローしています。たとえば、前回の実行（またはそのステップ実行の1つ）が`UNKNOWN`ステータスで終了した場合は次のとおりです。

```java
  throw new JobRestartException("Cannot restart job from UNKNOWN status. "
      + "The last execution ended with a failure that could not be rolled back, "
      + "so it may be dangerous to proceed. Manual intervention is probably necessary.");
```

しかし、`SimpleJobOperator.restart(JobExecution)`は広範な`Exception`をキャッチし、新しいメッセージを組み立て直しています。

```java
  try {
      return run(job, parameters);
  }
  catch (Exception e) {
      throw new JobRestartException(
          String.format(ILLEGAL_STATE_MSG, "job execution already running", jobName, parameters), e);
  }
```

そのため、正確なメッセージは原因（cause）に格下げされ、最上位のメッセージは誤って「job execution already running」と示します。実際にはジョブは実行中ではない（`UNKNOWN`であるか、すでに完了しているか、パラメータが無効だった）にもかかわらずです。

## 影響

実際の問題が手動介入を必要とする`UNKNOWN`ステータスの実行である場合でも、ユーザーやログには「job execution already running」と表示され、誤ったデバッグの方向へ導いてしまいます。同じ隠蔽により、`JobInstanceAlreadyCompleteException`と`InvalidJobParametersException`にも誤ったメッセージが付けられます。

## 期待される動作

`restart(JobExecution)`は実際の理由を表面化させるべきです。つまり、ランチャーの`JobRestartException`をそのまま伝播し、「already running」のメッセージは本当に実行中の場合（`JobExecutionAlreadyRunningException`）にのみ使用するべきです。

## 再現方法

最後の実行が`UNKNOWN`ステータスで終了した`JobExecution`を再起動します（例：並行する停止処理の下で、ステップの最終メタデータの保存が失敗した場合）。その結果スローされる`JobRestartException`は、`UNKNOWN`ステータスという理由ではなく「job execution already running」を報告します。

## 修正案

広範な`catch (Exception e)`を型ごとの処理に置き換えます。`JobExecutionAlreadyRunningException`のみを「already running」としてラップし、`JobRestartException`は変更せずに再スローし、`JobInstanceAlreadyCompleteException` / `InvalidJobParametersException`はそれぞれ独自のメッセージでラップします。

## コメント

### コメント 1 by hiSandog (2026-07-03)

これは`SimpleJobOperator.restart(JobExecution)`における単純な契約上のバグのように見えます。ラッパー例外は、ランチャーの具体的な再起動失敗の理由を置き換えることなく、コンテキストを追加するべきです。リグレッションテストでは、前回の実行が`UNKNOWN`であるケースをカバーし、最終的な`JobRestartException`のメッセージに元の「Cannot restart job from UNKNOWN status」というテキストが引き続き含まれ、元の例外が原因（cause）として保持されていることをアサートできます。そうすれば、ランチャーの動作を変更することなく、オペレーターAPIを有用なものに保てます。
