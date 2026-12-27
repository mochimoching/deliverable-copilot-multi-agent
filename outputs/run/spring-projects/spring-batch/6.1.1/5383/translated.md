*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 21:55:31に生成されました）*

# 統合テスト全体でPostgreSQLのTestcontainersイメージバージョンを揃える

**Issue番号**: #5383
**状態**: closed | **作成者**: config25 | **作成日**: 2026-04-21
**ラベル**: type: task, in: build
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5383

## 内容

  ## 問題

  Testcontainersベースの統合テストで使用されているPostgreSQLイメージのバージョンが、
  ファイル間でずれてしまっています。現在の状況は次のとおりです。

  - `postgres:18.1` を使用しているファイル:
    - `spring-batch-core/.../migration/PostgreSQLMigrationScriptIntegrationTests.java`

  - `postgres:17.5` を使用しているファイル:
    - `spring-batch-core/.../PostgreSQLJobRepositoryIntegrationTests.java`
    - `spring-batch-infrastructure/.../PostgresPagingQueryProviderIntegrationTests.java`
    - `spring-batch-samples/.../PostgreSQLJpaIntegrationTests.java`

  このずれは、コミット `0d1b5b103`（"Refine contribution [#4954](https://github.com/spring-projects/spring-batch/issues/4954)"）で生じました。
  このコミットではマイグレーションテストのみが `postgres:18.1` に更新され、他の
  3つのファイルは、コミット `584c3c6ea`（PR [#4889](https://github.com/spring-projects/spring-batch/issues/4889)、2025年6月）での以前の一括アップグレードによる
  `postgres:17.5` のまま残されました。

  その結果、マイグレーションスクリプトとその他のテストスイートが、
  異なるPostgreSQLメジャーバージョンに対して検証されています。

  ## 修正案

  4つのファイルすべてを、メンテナーが選択した最新のバージョンに合わせて `postgres:18.1` に
  揃えます。

  この件についてPRを提出したいと考えています。
