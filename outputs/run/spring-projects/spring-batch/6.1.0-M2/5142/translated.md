*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 22:52:01に生成されました）*

# JobExecutionのidとパラメータを取得するStepExecutionの簡易getterを非推奨化

**Issue番号**: #5142
**状態**: closed | **作成者**: banseok1216 | **作成日**: 2025-12-07
**ラベル**: type: task, in: core
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5142

## 内容

### 期待される動作

`StepExecution`は、自身を包含する`JobExecution`とその関連データ(ID、パラメータなど)にアクセスするための、単一の明白な方法を公開すべきです。すなわち、`getJobExecution()`を経由し、その後`JobExecution`の標準的なgetterを使用する方法です。

```java
stepExecution.getJobExecution().getId();
stepExecution.getJobExecution().getJobParameters();
```

`StepExecution`の以下の簡易メソッドは非推奨とし、次のメジャーバージョン(7.x)での削除を予定すべきです。

```java
// StepExecution
public long getJobExecutionId();
public JobParameters getJobParameters();
```

これにより、公開APIの一貫性が高まり、ユーザーが常に単一の標準的な方法で集約をたどるよう促すことができます。

### 現在の動作

`StepExecution`は現在、以下のメソッドを公開しています。

```java
/**
 * Accessor for the job execution ID.
 * @return the {@code jobExecutionId}.
 */
// TODO What is the added value of that?
public long getJobExecutionId() {
    return this.jobExecution.getId();
}

/**
 * Convenience method to get the current job parameters.
 * @return the {@link JobParameters} from the enclosing job or empty if that is
 * {@code null}.
 */
// TODO What is the added value of that?
public JobParameters getJobParameters() {
    return this.jobExecution.getJobParameters();
}
```

これらのメソッドは`jobExecution`に対する非常に薄いラッパーであり、コード自体にも、その付加価値を疑問視するTODOがすでに含まれています。

同時に、フレームワークの多くの箇所では、すでに`JobExecution`/`JobInstance`の集約を介して同じ情報に直接アクセスしています。例えば以下のとおりです。

```java
// StepExecutionUtils.execute(..)
StepExecutionEvent stepExecutionEvent = new StepExecutionEvent(
    stepExecution.getStepName(),
    stepExecution.getJobExecution().getJobInstance().getJobName(),
    stepExecution.getId(),
    stepExecution.getJobExecution().getId()
);

// MessageChannelPartitionHandler#doHandle(..)
long jobExecutionId = managerStepExecution.getJobExecution().getId();
```

ジョブ実行のidやジョブパラメータを必要とする新しいコードでは、以下を使用できます(そして、すでに使用しています)。

```java
stepExecution.getJobExecution().getId();
stepExecution.getJobExecution().getJobParameters();
```

したがって、これらの簡易メソッドによって初めて可能になることは何もなく、いずれも既存のモデルAPIで素直に表現できます。

### コンテキスト

* **バージョン**: 6.0.x系を見ています。
* **ユースケース**: `integration/chunk`領域(例えば`ChunkTaskExecutorItemWriter`とその関連コード)で作業している際に、`JobExecution`と`JobInstance`の同じデータに到達する方法が現在複数あることに気付きました。
  * `stepExecution.getJobExecutionId()`
  * `stepExecution.getJobExecution().getId()`
  * `stepExecution.getJobExecution().getJobInstance().getId()`
* **問題**: 同じ概念に対して複数の公開エントリポイントがあること(特に、その価値をすでに疑問視するTODOコメントが付いているもの)は、APIの公開範囲を必要以上に大きくし、コードベースとユーザーアプリケーションの全体で一貫性のない使用パターンを招きます。
* **提案**:
  1. `StepExecution`で以下を非推奨にする:
     ```java
     /**
      * @deprecated use {@link #getJobExecution().getId()} instead
      */
     @Deprecated(since = "6.0", forRemoval = true)
     public long getJobExecutionId() { ... }

     /**
      * @deprecated use {@link #getJobExecution().getJobParameters()} instead
      */
     @Deprecated(since = "6.0", forRemoval = true)
     public JobParameters getJobParameters() { ... }
     ```
  2. 必要な箇所で`getJobExecution().getId()`と`getJobExecution().getJobParameters()`を一貫して使用するように、フレームワークのコードを更新する。
  3. 次の大規模なクリーンアップ作業の一環として、7.xで両方のメソッドを削除する。

これにより、モデルAPIの焦点が絞られた一貫性のある状態を保ちつつ、現在これらの簡易メソッドに依存している可能性のある外部ユーザーに対して、適切な非推奨期間を提供できます。

この要望は、イミュータブルなドメインモデルエンティティを導入したspring-projects/spring-batch@90d8959のリファクタリングに関連しています。
