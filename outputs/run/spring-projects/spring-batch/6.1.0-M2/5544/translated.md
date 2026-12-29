*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:47:51に生成されました）*

# リポジトリ/DAOレベルのカウントメソッドではジョブ/ステップの存在を正しく検証できない

**Issue番号**: #5544
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2026-09-17
**ラベル**: type: bug, in: core, status: for-internal-team, api: deprecation
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5544

## 内容

`JobRepository`/`JobExplorer`/`JobInstanceDao`/`StepExecutionDao`は、指定された識別子が不明な場合に`NoSuchJobException` / `NoSuchStepException`をスローすると文書化されている(または [#5252](https://github.com/spring-projects/spring-batch/issues/5252) により期待されている)カウントメソッドを公開しています。これらのレイヤーはいずれも、既知のジョブのレジストリ(`JobRegistry`)や、ジョブに宣言されたステップの構成にアクセスできません。参照できるのは*永続化された実行履歴*だけです。そのため、「この識別子は不明か」という問いには、「識別子は有効だが、単にまだ一度も実行されていない」という非常に一般的なケースで誤検知を起こすことなく、このレイヤーで答えることはできません。

既存の`JobInstanceDao`の実装は、いずれも過去のインスタンスのみから「不明なジョブ」を推測しているため、すでにこの点を誤っています。完全に設定されていても一度も起動されていないジョブでは、誤って`NoSuchJobException `がスローされることになります。`JobInstanceDao#getJobInstanceCount`には、DAO/JobExplorerの委譲チェーンとテストを除き、コードベース内に内部の呼び出し元がまったくありません。

`StepExecutionDao#getStepExecutionCount`については、識別子が存在するかどうかの区別を必要とする実際の呼び出し元はありません。内部の呼び出し元は2つとも、「不明」と「ゼロ」を同じものとして扱っています。
- `SimpleStepHandler#shouldStart`: 修正 [#5257](https://github.com/spring-projects/spring-batch/issues/5257) は`NoSuchStepException`をキャッチし、0として扱います。
- `JobFlowExecutor#isStepRestart`: `NoSuchStepException`をキャッチし、falseを返します。

存在を正しく検証できる唯一の場所にはレジストリが必要ですが(これはジョブオペレーターのレベルにあります)、このレイヤーにはそれがありません。このことから、存在の検証は`JobRepository`/`DAO`の関心事ではなく、`JobOperator`(開始/再起動時)の関心事であることが確認できます。

現在の設計では、パッケージの循環依存も明らかになっています。`NoSuchJobException`は`org.springframework.batch.core.launch`で定義されていますが、`org.springframework.batch.core.repository`(`JobRepository`、`JobInstanceDao`など)からインポートされ、スローされています。一方、`org.springframework.batch.core.launch.support`は正しく`repository`に依存しています(オペレーターは永続化の上に位置します)。その結果、repository ↔ launch のパッケージ循環が生じています。同じパターンは`NoSuchStepException`にも存在します(`org.springframework.batch.core.step`パッケージで定義され、`repository`パッケージで使用されている一方、stepは`repository`に依存しています)。

ここでの目標は、これらのリポジトリ/DAOレベルのカウントメソッドから`throws NoSuchJobException` / `throws NoSuchStepException`の契約を削除し、存在の検証を、レジストリが利用可能な`JobOperator`レイヤーのみに留めることです。これは、非推奨化してから削除するサイクルで行う必要があります。
- チェック例外を伴わない並行メソッドを導入する(`countJobInstances`、`countStepExecutions`、DAOと同じ命名)
- 現在のメソッドを6.1で非推奨とし、7.0で削除する
- 内部の呼び出し箇所を、新しいメソッドを使用するように移行する(機能的な破壊的変更なし)

---

関連する課題:

- [#5124](https://github.com/spring-projects/spring-batch/issues/5124)
- [#5252](https://github.com/spring-projects/spring-batch/issues/5252)
