*このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.5)によって2026年12月27日に生成されました。*

## 課題概要

リモートパーティションジョブを再起動すると、アグリゲーターに空の `StepExecution` リストが渡されます（[#5158](https://github.com/spring-projects/spring-batch/issues/5158)）。その結果、全パーティションが成功済みでも、コントローラージョブが FAILED のままになります。

コントローラーは Spring Batch の用語ではマネージャーにあたります。アグリゲーター（`StepExecutionAggregator`）は、各パーティションの `StepExecution` の結果（件数など）をコントローラー側のステップに集約します。`SimpleStepExecutionSplitter` の `split()` は、再起動時に「再実行が必要なパーティション」だけを返すと決まっています。

報告者は、コントローラー停止中（Pod の強制終了など）にワーカーがパーティションを完了し、その後コントローラーを再起動した場合に再現しています。再現用サンプルは [brian-mcnamara/SpringBatch6（shutdownAggregator ブランチ）](https://github.com/brian-mcnamara/SpringBatch6/tree/shutdownAggregator)です。報告バージョンは 6.0.0 で、batch 5 でも発生するとのことです。

**副次的な問題**（コメント8でメンテナーが指摘）: 集約メトリクスの誤りは、全パーティションが完了していたケースに限りません。2パーティションのうち1つが完了、1つが失敗し、各3件を書き込んだ場合、1回目の実行は FAILED で `writeCount` が 6 になります。再起動後は COMPLETED になりますが、`writeCount` は 3 に減ります。本来は 6 です。

議論では、当初は意図された動作と見られましたが、全パーティションが成功しているのにジョブが FAILED になるため、後にバグと判断されました。関連: [#4831](https://github.com/spring-projects/spring-batch/issues/4831)

**影響の範囲**: 該当するのは、リモートパーティションを使い、コントローラー停止中にワーカーがパーティションを完了し、その後に再起動する場合です。症状は、ジョブが FAILED のままになることと、`writeCount` が過少になることです。6.1.0-RC1 で修正されます。

## 原因

報告時点では、`SimpleStepExecutionSplitter` が完了済みの実行を除外することが原因と見られていました。

最終的なメンテナーの結論（コメント8）では、`split()` は仕様どおりで問題ありません。変えると、`split()` を直接呼ぶ `PartitionHandler` が完了済みの作業を再度ワーカーに投入してしまいます。`PartitionHandler` は、今回実行したパーティションの `StepExecution` を返します。

実際のバグは `PartitionStep` にあります。再起動時の流れは次のとおりです。

1. `split()` は完了済みのパーティションを返しません。
2. そのため `PartitionHandler` の結果が空になります。
3. `PartitionStep` は、この空の結果をそのまま集約対象にします。
4. 結果として、完了済みの分が集約対象から抜け落ちます。

「今回実行した分」と「集約すべき分」は本来別の集合ですが、`PartitionStep` は同じものとして扱っていました。加えて `RemoteStepExecutionAggregator` も、現在の `JobExecution` に属さない `StepExecution` をすべて破棄していました。

## 対応方針

コミット `57558bd35` で修正されました。
- `PartitionStep` は、ハンドラーの結果と、同じジョブインスタンスの以前の実行で完了済みのパーティションとの和集合を集約対象にします。
- パーティション名をキーにして二重カウントを防ぎます。
- `RemoteStepExecutionAggregator` に小さな変更を加えます。
- `split()` の契約は変更しません。

この修正で、`writeCount` の誤りも解消されます。

注記: `input_diff.txt` の diff は、不採用となった [PR [#5318](https://github.com/spring-projects/spring-batch/issues/5318)](https://github.com/spring-projects/spring-batch/pull/5318) のものです。`split()` に完了済みのパーティションも返させ、ハンドラー側で再実行を避ける方式でした。これは `split()` の契約を変えるため、マージされた修正とは方針が逆です。採用しなかった理由は [#5318](https://github.com/spring-projects/spring-batch/issues/5318) に書かれています。`57558bd35` の diff は手元にないため、変更ファイルやコードの詳細は本文の説明からしか確認できません。

## バグの発生タイミング

- **バージョン**: 報告時点は 6.0.0（Spring Boot 4.0.0、JDK21）です。batch 5 でも発生するとのことですが、5.x のどのバージョンからかは不明です。修正は 6.1.0-RC1 に含まれます。
- **バグが発生したコミット**: 不明です。修正コミットは `57558bd35` です（URL は不明）。
