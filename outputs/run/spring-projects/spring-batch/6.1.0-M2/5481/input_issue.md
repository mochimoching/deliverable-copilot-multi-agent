# JsonFunctionalTests fails on Windows due to CRLF

**Issue番号**: #5481
**状態**: closed | **作成者**: noojung | **作成日**: 2026-08-05
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5481

## 内容

**Bug description**
When running tests in the `spring-batch-samples` on Windows 11, JsonFunctionalTests.testJsonReadingAndWriting fails due to line ending mismatches (CRLF vs LF).

Git checks out test resource files using with CRLF on Windows, which alters the generated file checksums during comparison assertions and causes test failures. 

Would it make sense to use a `.gitattributes` file to enforce LF line endings?

**Environment**
- OS: Windows 11
- Git Setting: core.autocrlf = true (default on Windows)

**Steps to reproduce**
1. Clone the repository on a Windows 11 environment with default Git settings (core.autocrlf = true).
2. Run the test suite for spring-batch-samples:
`./mvnw test -pl spring-batch-samples -Dtest=JsonFunctionalTests`

**Expected behavior**
`JsonFunctionalTests.testJsonReadingAndWriting()` should pass consistently across all host operating systems.

**Minimal Complete Reproducible example**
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

Thank you for raising this. I merged #5491 to normalize line endings before file comparison.

I also introduced a common gitattributes file to enforce LF line endings, see  d7c905a886088f0cd236775ba1ece5233256379a (existing Windows clones need `git add --renormalize .`)
