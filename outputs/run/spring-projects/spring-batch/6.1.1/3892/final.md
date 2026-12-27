*このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.5)によって2026年12月27日 20:22:46に生成されました。*

# Docker コンテナ内でのビルド失敗

## 課題概要

Docker コンテナ（root 実行）でビルドすると、`spring-batch-infrastructure` モジュールのテスト `FlatFileItemWriterTests.testOpenWithNonWritableFile` が失敗します（[#3892](https://github.com/spring-projects/spring-batch/issues/3892)）。再現環境は `maven:3-openjdk-8` イメージ上での `./mvnw package` です。

失敗時のアサーションメッセージは次のとおりです。

```
Should be readonly file: file [.../target/no-such-file.foo]
```

**補足（root ユーザーと権限チェック）**: Docker コンテナ内の JVM は既定で root ユーザーとして動きます。Linux の root は通常のファイル権限ビット（読み取り専用など）を無視して読み書きできるため、「読み取り専用にしたはずのファイルが書き込み可能と判定される」ことが起こります。

**業務への影響**:

- 製品コードは変わらず、バッチアプリの実行時動作には影響しません。
- 自社でソースからビルドしたりテストを実行したりする場合、root 実行の CI や Docker コンテナでこのテストが落ち得ます。
- 回避策は root 以外のユーザーで実行することです。また 6.1.1 以降で修正される見込みです（マイルストーンからの推測）。

## 原因

root ユーザーは OS の権限チェックを素通りするため、テスト内で `File#setReadOnly` を呼んで読み取り専用にしても、`File#canWrite` が `true` を返します（コメントでの調査: dnl50。参考: [UnixFileSystem_md.c](https://github.com/AdoptOpenJDK/openjdk-jdk8u/blob/master/jdk/src/solaris/native/java/io/UnixFileSystem_md.c#L129)）。その結果、`assertFalse(file.getFile().canWrite(), ...)` が失敗します。つまりテストが「実行ユーザーが root ではないこと」を暗黙に前提にしていたことが原因です。

別のコメント（snate）でも再現が確認され、root 以外のユーザーを持つイメージ（例: [jtim/maven-non-root](https://hub.docker.com/r/jtim/maven-non-root)）を使うとビルドが成功したと報告されています。

## 対応方針

コメントで提案された回避策は、JVM を root 以外のユーザーで実行することです（環境側での回避）。

[PR [#5609](https://github.com/spring-projects/spring-batch/issues/5609)](https://github.com/spring-projects/spring-batch/pull/5609) のテスト修正は `FlatFileItemWriterTests.java` の `testOpenWithNonWritableFile` のみで、`FlatFileItemWriter` 本体など製品コードの変更はありません。

- 修正前: `FileSystemResource` で実ファイルを作成し、`setReadOnly()` で読み取り専用にして `canWrite()` が `false` になることを前提にしていた
- 修正後: Mockito で `File`（`exists()` が `true`、`canWrite()` が `false`）と `WritableResource`（`getFile()` がそのモック `File` を返す）をモックする。実ファイルを作らないので、root で実行しても結果が変わらない

コメントの回避策は root 以外での実行で、PR [#5609](https://github.com/spring-projects/spring-batch/issues/5609) はテスト側でモックを使い、実行ユーザーに依存しないようにしたものです。コメントに PR への言及がないため、この PR が issue をクローズしたという根拠はありません。どのバージョンから直るかは、マイルストーン 6.1.1 から読み取れます（PR とマイルストーンの対応は推測）。

## バグの発生タイミング

- ラベルは `type: bug`（`in: build`）ですが、実態は製品コードの不具合ではなく、テストが root 実行環境に依存して失敗する問題です。
- 発生バージョン・コミット: Spring Batch 5.0.0-SNAPSHOT（2021-04-21）のログで確認済みです。それ以前は不明です。issue のマイルストーンは 6.1.1 です。
- 参考リンク: [Issue [#3892](https://github.com/spring-projects/spring-batch/issues/3892)](https://github.com/spring-projects/spring-batch/issues/3892)、[PR [#5609](https://github.com/spring-projects/spring-batch/issues/5609)](https://github.com/spring-projects/spring-batch/pull/5609)
