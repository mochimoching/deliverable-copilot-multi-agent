# Add support for custom collection prefix in MongoDB Job repository

**Issue番号**: #4980
**状態**: closed | **作成者**: gyuyeol | **作成日**: 2025-09-22
**ラベル**: type: feature, in: core
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/4980

## 内容

**Expected Behavior**

EnableMongoJobRepository should accept a collectionPrefix so that a prefix can be specified for the MongoDB collections used by the job repository.

**Current Behavior**

At the moment this feature does not exist. Adding it would mirror the existing tablePrefix option in EnableJdbcJobRepository, enabling multi‑application support, environment isolation, and easier management of the underlying collections.

**Context**

A workaround could be implemented by modifying MongoJobRepositoryFactoryBean and a few DAO classes. However, it would be preferable to provide this functionality as a built‑in feature.

## コメント

### コメント 1 by SHINMH (2025-09-29)

Hi, I’m interested in working on this issue. Could I take this up?

### コメント 2 by fmbenhassine (2025-09-30)

@SHINMH Sure, thank you for your offer to help!

Contributions are welcome.
