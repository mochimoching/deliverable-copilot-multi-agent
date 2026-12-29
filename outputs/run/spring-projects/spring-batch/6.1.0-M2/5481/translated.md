*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:46:00に生成されました）*

# WindowsでCRLFが原因でJsonFunctionalTestsが失敗する

**Issue番号**: #5481
**状態**: closed | **作成者**: noojung | **作成日**: 2026-08-05
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5481

## 内容

**バグの説明**
Windows 11で`spring-batch-samples`のテストを実行すると、行末の不一致（CRLFとLF）が原因で`JsonFunctionalTests.testJsonReadingAndWriting`が失敗します。

Windowsでは、Gitがテストリソースファイルを CRLF でチェックアウトします。これにより、比較アサーションの際に生成されるファイルのチェックサムが変わり、テストの失敗を引き起こします。

`.gitattributes`ファイルを使用して、行末をLFに強制するのは理にかなっているでしょうか？

**環境**
- OS: Windows 11
- Git の設定: `core.autocrlf = true`（Windowsでのデフォルト）

**再現手順**
1. デフォルトのGit設定（`core.autocrlf = true`）のWindows 11環境でリポジトリをクローンします。
2. `spring-batch-samples`のテストスイートを実行します:
`./mvnw test -pl spring-batch-samples -Dtest=JsonFunctionalTests`

**期待される動作**
`JsonFunctionalTests.testJsonReadingAndWriting()`は、すべてのホストオペレーティングシステムで一貫して成功する必要があります。

**最小限の完全な再現可能な例**
```
[ERROR] Tests run: 1, Failures: 1, Errors: 0, Skipped: 0, Time elapsed: 1.979 s <<< FAILURE! -- in org.springframework.batch.samples.file.json.JsonFunctionalTests
[ERROR] org.springframework.batch.samples.file.json.JsonFunctionalTests.testJsonReadingAndWriting -- Time elapsed: 1.957 s <<< FAILURE!
org.opentest4j.AssertionFailedError: expected: <94aaf821bbf8778e60af809a1759befc> but was: <e60a4e5156405dd012e0682933232dc5>
	at org.junit.jupiter.api.AssertionFailureBuilder.build(AssertionFailureBuilder.java:158)
	at org.junit.jupiter.api.AssertionFailureBuilder.buildAndThrow(AssertionFailureBuilder.java:139)
	at org.junit.jupiter.api.AssertEquals.failNotEqual(AssertEquals.java:201)
	at org.junit.jupiter.api.AssertEquals.assertEquals(AssertEquals.java:184)
	at org.junit.jupiter.api.AssertEquals.assertEquals(AssertEquals.java:179)
	at org.junit.jupiter.api.Assertions.assertEquals(Assertions.java:1188)
	at org.springframework.batch.samples.file.json.JsonFunctionalTests.assertFileEquals(JsonFunctionalTests.java:63)
	at org.springframework.batch.samples.file.json.JsonFunctionalTests.testJsonReadingAndWriting(JsonFunctionalTests.java:57)
[INFO]
[INFO] Results:
[INFO]
[ERROR] Failures:
[ERROR] JsonFunctionalTests.testJsonReadingAndWriting:58->assertFileEquals:64 expected: <94aaf821bbf8778e60af809a1759befc> but was: <e60a4e5156405dd012e0682933232dc5>
[INFO]
[ERROR] Tests run: 1, Failures: 1, Errors: 0, Skipped: 0
[INFO]
[INFO] ------------------------------------------------------------------------
[INFO] BUILD FAILURE
[INFO] ------------------------------------------------------------------------
[INFO] Total time: 6.775 s
[INFO] Finished at: 2026-08-05T23:54:58+09:00
[INFO] ------------------------------------------------------------------------
```

## コメント

### コメント 1 by fmbenhassine (2026-08-28)

この問題を提起していただきありがとうございます。ファイル比較の前に行末を正規化するため、[#5491](https://github.com/spring-projects/spring-batch/issues/5491) をマージしました。

また、行末をLFに強制するための共通のgitattributesファイルも導入しました。d7c905a886088f0cd236775ba1ece5233256379a を参照してください（既存のWindowsのクローンでは`git add --renormalize .`が必要です）。
