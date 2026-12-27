# Docker コンテナ内でのビルド失敗

**Issue番号**: #3892
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2021-04-21
**ラベル**: in: build, type: bug
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/3892

## 内容

Docker コンテナ内でプロジェクトをビルドしようとすると、次のエラーで失敗します。

```
[ERROR] Failures:
[ERROR]   FlatFileItemWriterTests.testOpenWithNonWritableFile:536 Should be readonly file: file [/spring-batch/spring-batch-infrastructure/target/no-such-file.foo]
[INFO]
[ERROR] Tests run: 1597, Failures: 1, Errors: 0, Skipped: 16
[INFO]
[INFO] ------------------------------------------------------------------------
[INFO] Reactor Summary for Spring Batch 5.0.0-SNAPSHOT:
[INFO]
[INFO] Spring Batch ....................................... SUCCESS [04:22 min]
[INFO] Spring Batch Infrastructure ........................ FAILURE [01:18 min]
[INFO] Spring Batch Core .................................. SKIPPED
[INFO] Spring Batch Test .................................. SKIPPED
[INFO] Spring Batch Integration ........................... SKIPPED
[INFO] Spring Batch Samples ............................... SKIPPED
[INFO] Spring Batch JSR-352 TCK ........................... SKIPPED
[INFO] Spring Batch Docs .................................. SKIPPED
[INFO] ------------------------------------------------------------------------
[INFO] BUILD FAILURE
[INFO] ------------------------------------------------------------------------
[INFO] Total time:  05:40 min
[INFO] Finished at: 2021-04-21T08:55:27Z
[INFO] ------------------------------------------------------------------------
[ERROR] Failed to execute goal org.apache.maven.plugins:maven-surefire-plugin:2.22.2:test (default-test) on project spring-batch-infrastructure: There are test failures.
[ERROR]
[ERROR] Please refer to /spring-batch/spring-batch-infrastructure/target/surefire-reports for the individual test results.
[ERROR] Please refer to dump files (if any exist) [date].dump, [date]-jvmRun[N].dump and [date].dumpstream.
[ERROR] -> [Help 1]
[ERROR]
[ERROR] To see the full stack trace of the errors, re-run Maven with the -e switch.
[ERROR] Re-run Maven using the -X switch to enable full debug logging.
[ERROR]
[ERROR] For more information about the errors and possible solutions, please read the following articles:
[ERROR] [Help 1] http://cwiki.apache.org/confluence/display/MAVEN/MojoFailureException
[ERROR]
[ERROR] After correcting the problems, you can resume the build with the command
[ERROR]   mvn <args> -rf :spring-batch-infrastructure
```

問題の再現手順:

```
$ docker run -it maven:3-openjdk-8 bash
# git clone https://github.com/spring-projects/spring-batch.git
# cd spring-batch
# ./mvnw package
```

## コメント

### コメント 1 by dnl50 (2021-05-01)

調査したところ、`File#canWrite` メソッドが委譲している `FileSystem#checkAccess` メソッドのネイティブ実装に問題があるようです。HotSpot の実装は、JVM がファイルに書き込めるかどうかを確認するために `access` C 関数を使用しています（[UnixFileSystem_md.c](https://github.com/AdoptOpenJDK/openjdk-jdk8u/blob/master/jdk/src/solaris/native/java/io/UnixFileSystem_md.c#L129) を参照）。Docker コンテナ内では JVM が root ユーザーで実行されるため、失敗するテスト内で `File#setReadOnly` メソッドを呼び出した後にファイルモードビットが正しく設定されている（444）にもかかわらず、root ユーザーはすべてのファイルを読み書きできるため、`access` 関数は `0`（書き込み可能）を返します。その結果、ファイルが書き込み可能であるため、テストケースのアサーションが失敗します。

JVM を root 以外のユーザーで実行すれば、この問題は解決するはずです。

### コメント 2 by snate (2021-07-09)

この問題を再現でき、@dnl50 が提案した解決策が実際に有効であることを確認しました。
root 以外のユーザーを持つイメージ（例: https://hub.docker.com/r/jtim/maven-non-root ）を使用すると、ビルドは成功します。
