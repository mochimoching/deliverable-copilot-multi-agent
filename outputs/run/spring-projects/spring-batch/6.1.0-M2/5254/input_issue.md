# Deprecate Derby support since Apache Derby is retired

**Issue番号**: #5254
**状態**: closed | **作成者**: marschall | **作成日**: 2026-02-01
**ラベル**: type: task, in: core, api: deprecation
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5254

## 内容

From the [Apache Derby project site](https://db.apache.org/derby/)

> On 2025-10-10, the Derby developers voted to retire the project into a read-only state. Derby development and bug-fixing have ended. No further releases will be published. The Derby website and wiki are frozen in place. Derby JIRA issues are now read-only and new bugs cannot be logged. The user and developer lists are disabled and can be accessed only through their archives.

The last Apache Derby release was on 14 November 2023. We should probably first deprecate and the remove Derby support.

Spring Framework and Spring Boot will remove support

- https://github.com/spring-projects/spring-framework/issues/36042
- https://github.com/spring-projects/spring-boot/issues/48567

## コメント

### コメント 1 by fmbenhassine (2026-02-04)

Thank you for reporting this. Yes, I will deprecate Derby support for removal in 6.1 and schedule its removal in v7.0.
