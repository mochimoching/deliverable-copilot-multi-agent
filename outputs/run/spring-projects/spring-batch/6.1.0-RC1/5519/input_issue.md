# `DelimitedLineTokenizer` throws `StringIndexOutOfBoundsException` when a field is a single quote character

**Issue番号**: #5519
**状態**: closed | **作成者**: hunseonglee | **作成日**: 2026-09-03
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5519

## 内容

**Bug description**
`DelimitedLineTokenizer.substringWithTrimmedWhitespaceAndQuotesIfQuotesPresent` decides whether a token is quote-wrapped with:

```java
if ((line.length() >= 2) && isQuoteCharacter(line.charAt(start))
        && isQuoteCharacter(line.charAt(start + len - 1))) {
```

The length guard checks the whole *line* instead of the *token*. For a one-character token that is the quote character itself (e.g. the last field of `a,"`), both quote checks match the same character, `endIndex` becomes `-1`, and `line.substring(beginIndex, beginIndex - 1)` throws `StringIndexOutOfBoundsException`.

This is inconsistent with the whole-line case: `tokenize("\"")` already returns a literal `"` because the line-length guard is false there.

**Environment**
Spring Batch `main` at `cb69762` (6.0.x), also present in 5.x. JDK 21.

**Steps to reproduce**
```java
new DelimitedLineTokenizer().tokenize("a,\"");
// java.lang.StringIndexOutOfBoundsException: Range [3, 2) out of bounds for length 3
```

**Expected behavior**
A lone quote field is returned literally (`"`), consistent with `tokenize("\"")`. The guard should test the token length (`len >= 2`). I will submit a PR with a fix and tests.
