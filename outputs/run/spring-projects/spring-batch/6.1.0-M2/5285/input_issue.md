# Inaccurate JavaDoc of BatchStatus.isLessThanOrEqualTo

**Issue番号**: #5285
**状態**: closed | **作成者**: yuseogi0218 | **作成日**: 2026-02-13
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5285

## 内容

**Bug description**

The JavaDoc of `BatchStatus.isLessThanOrEqualTo(BatchStatus other)` is slightly misleading.

It currently states:

> @return {@code true} if this is less than {@code other}.

However, the method actually checks for `less than or equal to`.

**Expected behavior**

Update the JavaDoc to accurately reflect that the method returns true when this status is less than or equal to the given status.

> @return {@code true} if this is less than or equalt to {@code other}.

## コメント

### コメント 1 by yuseogi0218 (2026-02-13)

PR submitted: #5286 

### コメント 2 by hqqw2h-lgtm (2026-04-04)

I'd like to work on this. Will fix the JavaDoc to correctly state 'less than or equal to'.

### コメント 3 by fmbenhassine (2026-08-27)

Resolved with #5286
