## 課題概要

`JobRepository#findJobInstances(String)` でジョブ名を指定して `JobInstance` を検索すると、**名前の似た別ジョブのインスタンスまで返ることがある**というバグです（[#5651](https://github.com/spring-projects/spring-batch/issues/5651)）。JDBC のジョブリポジトリでは、ジョブ名に含まれる `_` と `%` が SQL のワイルドカードとして扱われていました。

**補足**

- **`JobInstance` と `JobRepository`**: `JobInstance` は「ジョブ名＋識別用のジョブパラメータ」で区別されるジョブの論理的な実行単位です。`JobRepository` はこうした実行管理用のメタデータを保存・検索する窓口で、JDBC の場合は `JobInstance` の検索 SQL を `JdbcJobInstanceDao` が持っています。
- **`LIKE` のワイルドカード**: SQL の `LIKE` では、`_` は「任意の1文字」、`%` は「0文字以上の任意の文字列」を表します。

### 再現例

```java
jobRepository.createJobInstance("import_job", new JobParameters());
jobRepository.createJobInstance("import-job", new JobParameters());

jobRepository.findJobInstances("import_job"); // 2件返る（期待は1件）
```

`import_job` の `_` が任意の1文字とみなされるため、`import-job` も条件に一致します。

| | 修正前 | 修正後 |
|---|---|---|
| 検索条件 | `JOB_NAME LIKE :jobName` | `JOB_NAME = :jobName` |
| `import_job` を指定した結果 | `import_job` と `import-job` | `import_job` のみ |
| 件数 | 2件 | 1件 |

修正前の処理の流れは次のとおりです（`JobRepository` から DAO への呼び出しは簡略化しています）。

```plantuml
@startuml
title 修正前: 別ジョブのインスタンスが混ざる流れ
participant "利用者のコード" as App
participant "JobRepository" as Repo
participant "JdbcJobInstanceDao" as Dao
database "ジョブリポジトリDB" as DB

App -> Repo : findJobInstances("import_job")
Repo -> Dao : ジョブ名で検索を依頼
Dao -> DB : WHERE JOB_NAME LIKE 'import_job'
note right of DB
  "_" は任意の1文字に一致するため
  import-job も条件に合う
end note
DB --> Dao : import_job, import-job
Dao --> Repo : 2件
Repo --> App : 2件（期待は1件）
@enduml
```

### 影響を受けるケース

次の条件がそろうと、意図しないインスタンスが結果に混ざる可能性があります。

- JDBC のジョブリポジトリを使っている
- `findJobInstances(String)` に、`_` や `%` を含むジョブ名を渡している
- そのジョブ名をパターンとみなしたときに一致する、別名のジョブが登録されている

`_` はジョブ名の区切り文字としてよく使われます。例外は発生せず結果の件数が増えるだけなので、気づきにくい点に注意が必要です。

## 原因

`JdbcJobInstanceDao` の SQL 定数 `FIND_JOB_INSTANCES_BY_JOB_NAME` が、検索条件に `LIKE` を使っていたためです。渡されたジョブ名が、単なる文字列ではなくパターンとして解釈されていました。

issue によると、`JdbcJobInstanceDao` のジョブ名による他の検索は `=` を使っており、MongoDB 用の `MongoJobInstanceDao` も完全一致で照合します。この検索だけが他と異なる挙動でした。なお、`LIKE` が使われた理由は入力情報からは確認できません。

## 対応方針

修正 PR [#5652](https://github.com/spring-projects/spring-batch/pull/5652) では、`JdbcJobInstanceDao` の `FIND_JOB_INSTANCES_BY_JOB_NAME` の条件を `LIKE` から `=` に変更し、ジョブ名を完全一致で検索するようにしました。

```diff
 SELECT JOB_INSTANCE_ID, JOB_NAME
 FROM %PREFIX%JOB_INSTANCE
-WHERE JOB_NAME LIKE :jobName
+WHERE JOB_NAME = :jobName
```

動作に関わる変更はこの1行だけで、diff に公開 API のシグネチャ変更は含まれません。

あわせて、テスト `testGetJobInstancesByNameDoesNotTreatUnderscoreAsWildcard` が追加されました。`import_job` と `import-job` を登録して `import_job` で検索し、結果が1件で、その名前が `import_job` であることを確認しています。

### アップグレード時の注意

以下は issue に記載された内容ではなく、SQL の変更から推測した影響です。

- `findJobInstances("import%")` のように、ワイルドカードを渡して部分一致検索として使っていたコードは、修正後は同じ結果を得られなくなります。
- 通常のジョブ名を渡しているだけなら、コードの変更は不要と考えられます。

### issue 本文と diff の整合性

原因と修正の方向は一致しており、矛盾はありません。ただし、次の2点で対象範囲に差があります。

- issue は `_` と `%` の両方を問題に挙げていますが、追加テストが確認しているのは `_` だけです。`%` の問題も、`=` への変更によって解消されます。
- issue は `JobRepository#findJobInstances(String)` の問題として報告されていますが、追加テストは `JdbcJobInstanceDao#getJobInstances` を直接呼び出しています。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 6.0.x および main（issue の記載による）。`JobRepository#findJobInstances(String)` は 6.0 で追加されたメソッドです。6.0.x のどのパッチバージョンから発生するかは、入力情報からは確認できません。
- **バグが発生したコミット**: 入力情報に記載がなく特定できないため、リンクは記載していません。
- **修正バージョン**: 6.1.1（マイルストーンによる）。6.0.x へのバックポート対象を示すラベル `for: backport-to-6.0.x` も付いていますが、実施状況は入力情報からは確認できません。
