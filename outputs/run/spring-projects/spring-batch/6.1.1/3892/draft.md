## 課題概要

Docker コンテナ内（`maven:3-openjdk-8` イメージ）でリポジトリを clone して `./mvnw package` を実行すると、`spring-batch-infrastructure` モジュールのテスト `FlatFileItemWriterTests.testOpenWithNonWritableFile` が失敗し、ビルドが止まるという課題です（[#3892](https://github.com/spring-projects/spring-batch/issues/3892)）。

失敗したアサーションは `Should be readonly file: file [.../target/no-such-file.foo]` です。Maven のマルチモジュールビルドでは、先行モジュールが失敗すると後続モジュールが `SKIPPED` になる（実行されない）ため、`Spring Batch Core` 以降がすべてスキップされています。

```
Tests run: 1597, Failures: 1, Errors: 0, Skipped: 16
Spring Batch Infrastructure ........ FAILURE
Spring Batch Core .................. SKIPPED  （以降も同様）
```

**補足（root ユーザーと権限チェック）**: Docker コンテナ内の JVM は既定で root ユーザーとして動きます。Linux の root は通常のファイル権限ビット（読み取り専用など）を無視して読み書きできるため、「読み取り専用にしたはずのファイルが書き込み可能と判定される」ことが起こります。

| 実行ユーザー | `setReadOnly()` 後のモード | `canWrite()` の結果 | テスト結果 |
|---|---|---|---|
| 一般ユーザー | 444 | `false` | 成功 |
| root（Docker 既定） | 444 | `true` | アサーション失敗 |

```plantuml
@startuml
participant "テスト" as T
participant "File" as F
participant "OS (access 関数)" as OS

T -> F : setReadOnly()
F --> T : true（モードは 444）
T -> F : canWrite()
F -> OS : access(path, W_OK)
alt 一般ユーザー
  OS --> F : 拒否
  F --> T : false
else root ユーザー
  OS --> F : 許可（権限ビットを無視）
  F --> T : true
  T -> T : assertFalse が失敗
end
@enduml
```

業務への影響としては、root で動く CI や Docker コンテナ内で Spring Batch 自体をビルド・テストする場合に影響します。製品コードの実行時動作に関する問題ではなく、ビルド（テスト）側の問題です。

## 原因

コメントでの調査（dnl50）によると、`File#canWrite` は内部で `FileSystem#checkAccess` のネイティブ実装に委譲され、HotSpot の実装は C の `access` 関数で書き込み可否を判定しています（[UnixFileSystem_md.c](https://github.com/AdoptOpenJDK/openjdk-jdk8u/blob/master/jdk/src/solaris/native/java/io/UnixFileSystem_md.c#L129)）。

Docker コンテナ内では JVM が root で動くため、テスト内で `File#setReadOnly` を呼んでモードが 444 になっても、`access` 関数は `0`（書き込み可能）を返します。その結果、`assertFalse(file.getFile().canWrite(), ...)` が失敗します。つまりテストが「実行ユーザーが root ではないこと」を暗黙に前提にしていたことが原因です。

別のコメント（snate）でも再現が確認され、root 以外のユーザーを持つイメージ（例: [jtim/maven-non-root](https://hub.docker.com/r/jtim/maven-non-root)）を使うとビルドが成功したと報告されています。

## 対応方針

**issue 本文・コメント側**: 提案されている回避策は、JVM を root 以外のユーザーで実行することです（環境側での回避）。

**diff 側**（[PR #5609](https://github.com/spring-projects/spring-batch/pull/5609) を参照した diff）: 変更は `FlatFileItemWriterTests.java` の `testOpenWithNonWritableFile` のみで、`FlatFileItemWriter` 本体など製品コードの変更はありません（著作権年の更新と Mockito の static import 追加を含みます）。

- 修正前: `FileSystemResource` で実ファイルを作成し、`setReadOnly()` で読み取り専用にして `canWrite()` が `false` になることを前提にしていた
- 修正後: Mockito で `File`（`exists()` が `true`、`canWrite()` が `false`）と `WritableResource`（`getFile()` がそのモック `File` を返す）をモックし、実ファイルを使わない

| 観点 | 修正前 | 修正後 |
|---|---|---|
| ファイル実体の操作 | 作成して読み取り専用化 | 行わない（モック） |
| 権限判定の依存先 | OS の `access` と実行ユーザー | モックの戻り値 |
| root 実行時の結果 | 失敗 | 実行ユーザーに依存しない（root でも `canWrite()` は `false` を返す） |

**統合と齟齬について**: issue 側は「root 以外で実行する」という環境側の回避策であるのに対し、diff はテスト側で環境依存を取り除くアプローチで、issue 本文にはこのテスト変更の記載はありません。この点は内容の差異です。また、コメントに PR への言及がないため、この diff が issue を解消するものと断定はできませんが、diff の内容は上記の原因（root による権限チェックの素通り）を回避できる変更と読み取れます（推測）。なお、issue 本文は 5.0 時代のログ、diff は `org.springframework.batch.infrastructure` パッケージ配下のパスで、時期のずれがありますが、これは矛盾ではなく経緯の差と考えられます（推測）。

## バグの発生タイミング

- ラベルは `type: bug`（`in: build`）ですが、実態は製品コードの不具合ではなく、テストが root 実行環境に依存して失敗する問題です。
- 発生バージョン: issue 本文のビルドログに `Spring Batch 5.0.0-SNAPSHOT` とあり、この時点（2021-04-21）で確認されています。これ以前から存在したかは入力からは分かりません。なお、issue のマイルストーンは 6.1.1 です。
- 発生コミット: 入力からは特定できません。
- 参考リンク: [Issue #3892](https://github.com/spring-projects/spring-batch/issues/3892)、[PR #5609](https://github.com/spring-projects/spring-batch/pull/5609)
