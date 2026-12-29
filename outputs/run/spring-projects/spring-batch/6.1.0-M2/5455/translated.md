*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:10:57に生成されました）*

# Spring Batch 6.xにおける保存時と取得時のJobParameterの型の扱いの不整合

**Issue番号**: #5455
**状態**: closed | **作成者**: kartee161990 | **作成日**: 2026-07-09
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5455

## 内容

## Spring Batch 6.0.4 - ジョブパラメータのシリアライズ/デシリアライズの不整合（`ClassNotFoundException: long`）

### 説明

Spring Batch 6.xでは、`JobRepository`によるジョブパラメータの永続化方法と、ジョブ実行を取得する際のデシリアライズ方法との間に不整合があるようです。

アプリケーションの起動時に、アプリケーションは以下を通じて最新のジョブ実行を問い合わせます。

```java
JobRepository#getLastJobExecution(...)
```

`BATCH_JOB_EXECUTION_PARAMS`からジョブパラメータを読み取る際に、Spring Batchは次の例外で失敗します。

### スタックトレース

```text
Caused by: java.lang.RuntimeException: java.lang.ClassNotFoundException: long
    at org.springframework.batch.core.repository.dao.jdbc.JdbcJobExecutionDao.getJobParameters(...)
```

Spring Batch 6.0.4の該当コードは次のとおりです。

```java
parameterType = Class.forName(rs.getString("PARAMETER_TYPE"));
```

データベースに以下が含まれている場合、

```text
PARAMETER_TYPE = long
```

Spring Batchは以下を実行します。

```java
Class.forName("long")
```

その結果、以下が発生します。

```text
java.lang.ClassNotFoundException: long
```

### データベースのデータ

テーブル: `BATCH_JOB_EXECUTION_PARAMS`

```text
JOB_EXECUTION_ID | PARAMETER_NAME | PARAMETER_TYPE | PARAMETER_VALUE
------------------------------------------------------------------
60647            | timestamp      | long           | 1783593900136
60648            | timestamp      | long           | ...
60649            | timestamp      | long           | ...
60650            | timestamp      | long           | ...
```

これらのエントリは、Spring Batch 6.0.4への移行後に作成されたものです。

### 重要な観察結果

これらの値は、Spring Batch自体によって書き込まれています。

ジョブは以下のように起動されます。

```kotlin
JobParametersBuilder()
    .addJobParameter(
        "timestamp",
        System.currentTimeMillis(),
        Long::class.java
    )
    .toJobParameters()
```

デバッグすると、以下のように表示されます。

```text
JobParameter{
    name='timestamp',
    value=1783595250009,
    type=long,
    identifying=true
}
```

これは、Spring Batchがパラメータの型を以下のように永続化していることを示しています。

```text
long
```

### 期待される動作

以下のいずれかが行われるべきです。

#### 選択肢1

Javaの完全修飾型名を永続化する。

```text
PARAMETER_TYPE = java.lang.Long
```

そして、後で以下により解決する。

```java
Class.forName("java.lang.Long")
```

#### 選択肢2

引き続き以下を永続化する。

```text
PARAMETER_TYPE = long
```

ただし、プリミティブ型の名前を正しくデシリアライズする。

### 実際の動作

Spring Batchは以下を書き込みます。

```text
PARAMETER_TYPE = long
```

しかし、後で以下を試みます。

```java
Class.forName("long")
```

これは以下で失敗します。

```text
java.lang.ClassNotFoundException: long
```

### 影響

コードが最新のジョブ実行を読み取るたびに、アプリケーションの起動が失敗します。例を以下に示します。

```kotlin
jobRepository
    .getLastJobInstance(jobName)
    ?.let(jobRepository::getLastJobExecution)
```

この失敗は、`BATCH_JOB_EXECUTION_PARAMS`から`JobParameters`を再構築する際に発生します。

### 環境

```text
Spring Batch 6.0.4
Oracle Database
```

設定:

```kotlin
@Configuration
class BatchInfrastructureConfig : JdbcDefaultBatchConfiguration()
```

### 備考

これは、古いバージョンのSpring Batchで作成されたメタデータに限った問題ではないようです。

失敗する行はSpring Batch 6.0.4自体によって作成されたもので、以下を含んでいます。

```text
PARAMETER_TYPE = long
```

これを、後でSpring Batchがデシリアライズできずに失敗します。

## コメント

### コメント 1 by quaff (2026-07-10)

@kartee161990 [#5456](https://github.com/spring-projects/spring-batch/issues/5456) を検証していただけますか？

### コメント 2 by kartee161990 (2026-07-10)

@quaff 迅速な対応をありがとうございます。

はい、これは私が直面しているものと同じ問題のようです。

失敗の原因を追跡したところ、Spring Batch 6.0.4の`JdbcJobExecutionDao#getJobParameters`に行き着きました。この例外は、Spring Batchが`BATCH_JOB_EXECUTION_PARAMS`からジョブパラメータを読み取り、以下を実行する際に発生します。

    Class.forName(rs.getString("PARAMETER_TYPE"))

影響を受ける行では、`PARAMETER_TYPE`に以下が含まれています。

    long

その結果、以下が発生します。

    java.lang.ClassNotFoundException: long

また、新しく作成されたSpring Batch 6.0.4の実行が、以下のように永続化されることも確認しました。

    PARAMETER_TYPE = long

私の調査によると、`Class.forName(...)`を`ClassUtils.forName(..., null)`に置き換えることで、私の環境でも問題が解決するはずです。

調査していただきありがとうございます。

### コメント 3 by kartee161990 (2026-07-10)

@quaff ちょっと気になったのですが、この修正は6.0.x系も対象になりますか？それとも新しいバージョンのみですか？

### コメント 4 by quaff (2026-07-10)

> [@quaff](https://github.com/quaff) ちょっと気になったのですが、この修正は6.0.x系も対象になりますか？それとも新しいバージョンのみですか？

私はメンテナーではありません。メンテナーは @fmbenhassine です。

### コメント 5 by seonwooj0810 (2026-07-14)

これに対するPRをチームに受け入れていただくことは可能でしょうか？

この不一致は、他に影響せず独立しており、再現可能なようです。`JdbcJobExecutionDao`では、`insertParameter`がパラメータの型を`type.getName()`で永続化するため（415行目付近）、プリミティブ型の`JobParameter`（例: `long.class`）は`"long"`として保存されます。読み取り時には、`getJobParameters`が`Class.forName(rs.getString("PARAMETER_TYPE"))`でこれを解決しますが（432行目付近）、プリミティブ型の名前はその方法ではロードできないため、`Class.forName("long")`は`ClassNotFoundException`をスローします。これが、`getLastJobExecution(...)`での`RuntimeException: java.lang.ClassNotFoundException: long`として表面化します。

最小限の修正は、`Class.forName`の代わりに`org.springframework.util.ClassUtils.forName(name, classLoader)`で型を解決することです。これは、通常のクラスに加えてプリミティブ型の名前（`long`、`int`、`boolean`、…）も処理します。このアプローチで問題なければ、プリミティブ型のジョブパラメータの保存と読み取りを往復で検証する回帰テストを付けて、喜んでPRを作成します。


### コメント 6 by quaff (2026-07-14)

> これに対するPRをチームに受け入れていただくことは可能でしょうか？

@seonwooj0810 すでにPR [#5456](https://github.com/spring-projects/spring-batch/issues/5456) があり、コメント https://github.com/spring-projects/spring-batch/issues/5455#issuecomment-4931043385 に投稿されています。



### コメント 7 by fmbenhassine (2026-08-26)

@kartee161990 この妥当な課題を報告していただきありがとうございます。

> ちょっと気になったのですが、この修正は6.0.x系も対象になりますか？それとも新しいバージョンのみですか？

はい、この修正は今後リリースされるv6.0.6で利用可能になります。
