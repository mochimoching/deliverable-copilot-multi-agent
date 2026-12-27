*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 21:56:49に生成されました。*

# 統合テスト全体でPostgreSQLのTestcontainersイメージバージョンを揃える

## 課題概要

Spring Batch 自身の統合テストでは、Testcontainers で PostgreSQL を起動しています。そのイメージのバージョンが、テストクラスによって `17.5` と `18.1` に分かれていたため、`18.1` に統一する課題です。

**Testcontainers とは**: テストの実行時に、データベースなどを Docker コンテナとして起動するためのライブラリです。`postgres:18.1` のようなイメージ名で、テストに使うデータベースのバージョンが決まります。

各テストクラスのバージョンは次のとおりです。

| モジュール | テストクラス | 変更前 | 変更後 |
|---|---|---|---|
| spring-batch-core | `PostgreSQLMigrationScriptIntegrationTests` | 18.1 | 18.1（変更なし） |
| spring-batch-core | `PostgreSQLJobRepositoryIntegrationTests` | 17.5 | 18.1 |
| spring-batch-infrastructure | `PostgresPagingQueryProviderIntegrationTests` | 17.5 | 18.1 |
| spring-batch-samples | `PostgreSQLJpaIntegrationTests` | 17.5 | 18.1 |

問題は、マイグレーションスクリプトとその他のテストが、異なる PostgreSQL メジャーバージョンで検証されていたことです。マイグレーションスクリプトは、Spring Batch のバージョンアップ時にメタデータテーブルの定義を更新する SQL です。検証するバージョンが分かれていると、ジョブリポジトリなど他の機能が 18 系でも動くことを、これらのテストでは確認できません。なお、このずれによってテストの失敗や不具合が起きたという記載は、issue にはありません。

**業務への影響**: 変更されるのは Spring Batch のテストコードだけです。フレームワークの API や実行時の動作は変わらないため、この変更を理由とするアプリケーション側の対応は不要です。

## 原因

過去のバージョン更新で、一部のテストだけが新しいバージョンに変更されたためです。

1. コミット `584c3c6ea`（PR [#4889](https://github.com/spring-projects/spring-batch/issues/4889)、2025年6月）の一括アップグレードで `postgres:17.5` になった。
2. コミット `0d1b5b103`（"Refine contribution [#4954](https://github.com/spring-projects/spring-batch/issues/4954)"）で、マイグレーションテストだけが `postgres:18.1` に更新され、他の3ファイルは `postgres:17.5` のまま残った。

## 対応方針

[PR [#5401](https://github.com/spring-projects/spring-batch/issues/5401)](https://github.com/spring-projects/spring-batch/pull/5401) で、課題概要の表で変更前が `17.5` だった3クラスの定数 `POSTGRESQL_IMAGE` を `postgres:18.1` に変更しています。`PostgreSQLMigrationScriptIntegrationTests` はすでに `18.1` だったため、変更していません。

```diff
- private static final DockerImageName POSTGRESQL_IMAGE = DockerImageName.parse("postgres:17.5");
+ private static final DockerImageName POSTGRESQL_IMAGE = DockerImageName.parse("postgres:18.1");
```

イメージ名は今もクラスごとに定義されています。一元管理の方法を探すという TODO コメントも残っているため、今後も同じずれが起きる可能性があります（diff からの推測）。
