*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:54:39に生成されました。*

# JobRepository#findJobInstances(String)がジョブ名の_と%をワイルドカードとして扱う

## 課題概要

`JobRepository#findJobInstances(String)` でジョブ名を指定して `JobInstance` を検索すると、**名前の似た別ジョブのインスタンスまで返ることがある**というバグです（[#5651](https://github.com/spring-projects/spring-batch/issues/5651)）。JDBC のジョブリポジトリでは、ジョブ名に含まれる `_` と `%` が SQL のワイルドカードとして扱われていました。

**補足**

- **`JdbcJobInstanceDao`**: JDBC のジョブリポジトリで、`JobInstance` の検索 SQL を実行する内部クラスです。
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

### 影響を受けるケース

次の条件がそろうと、意図しないインスタンスが結果に混ざる可能性があります。

- JDBC のジョブリポジトリを使っている
- `findJobInstances(String)` に、`_` や `%` を含むジョブ名を渡している
- そのジョブ名をパターンとみなしたときに一致する、別名のジョブが登録されている

`_` はジョブ名の区切り文字としてよく使われます。例外は発生しないため、気づきにくいバグです。たとえば検索結果を実行履歴の一覧表示や件数集計に使っていると、別ジョブの分まで含まれます。

## 原因

`JdbcJobInstanceDao` の SQL 定数 `FIND_JOB_INSTANCES_BY_JOB_NAME` が、検索条件に `LIKE` を使っていたためです。渡されたジョブ名が、単なる文字列ではなくパターンとして解釈されていました。

issue によると、`JdbcJobInstanceDao` のジョブ名による他の検索は `=` を使っており、MongoDB 用の `MongoJobInstanceDao` も完全一致で照合します。この検索だけが他と異なる挙動でした。

## 対応方針

修正 PR [#5652](https://github.com/spring-projects/spring-batch/pull/5652) では、`JdbcJobInstanceDao` の `FIND_JOB_INSTANCES_BY_JOB_NAME` の条件を `LIKE` から `=` に変更し、ジョブ名を完全一致で検索するようにしました。

```diff
 SELECT JOB_INSTANCE_ID, JOB_NAME
 FROM %PREFIX%JOB_INSTANCE
-WHERE JOB_NAME LIKE :jobName
+WHERE JOB_NAME = :jobName
```

`%PREFIX%` はテーブル名の接頭辞（既定は `BATCH_`）に置き換えられる目印で、今回のワイルドカードの問題とは関係ありません。

動作に関わる変更はこの1行だけで、diff に公開 API のシグネチャ変更は含まれません。

あわせて、テスト `testGetJobInstancesByNameDoesNotTreatUnderscoreAsWildcard` が追加されました。`import_job` と `import-job` を登録して `import_job` で検索し、結果が1件で、その名前が `import_job` であることを確認しています。`%` の問題も、`=` への変更によって解消されます（追加テストが確認しているのは `_` のみ）。

### アップグレード時の注意

以下は issue に記載された内容ではなく、SQL の変更から推測した影響です。

- `findJobInstances("import%")` のように、ワイルドカードを渡して部分一致検索として使っていたコードは、修正後は `import%` という名前のジョブそのものを探すため、通常は0件になります。アップグレード前に `findJobInstances` の呼び出し箇所を検索し、`%` や `_` をワイルドカードとして渡していないか確認してください。該当する場合は、ジョブ名の一覧を取得してアプリケーション側で絞り込むなどの書き換えが必要です。
- 通常のジョブ名を渡しているだけなら、コードの変更は不要と考えられます。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 6.0.x および main（issue 起票時点の開発ブランチ）（issue の記載による）。`JobRepository#findJobInstances(String)` は 6.0 で追加されたメソッドです。6.0.x のどのパッチバージョンから発生するかは、issue と修正 PR からは確認できません。
- **バグが発生したコミット**: issue と修正 PR には記載がなく、不明です。
- **修正バージョン**: 6.1.1（マイルストーンによる）。6.1.0 を使っている場合も、修正が入る 6.1.1 への更新を検討してください。6.0.x へのバックポート対象を示すラベル `for: backport-to-6.0.x` も付いていますが、実施状況は issue と修正 PR からは確認できません。6.0.x を使っている場合は、リリースノートで [#5651](https://github.com/spring-projects/spring-batch/issues/5651) の修正が含まれるか確認してください。
