*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 01:45:32に生成されました）*

# BatchStatus.isLessThanOrEqualToの不正確なJavaDoc

**Issue番号**: #5285
**状態**: closed | **作成者**: yuseogi0218 | **作成日**: 2026-02-13
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5285

## 内容

**バグの説明**

`BatchStatus.isLessThanOrEqualTo(BatchStatus other)`のJavaDocは、やや誤解を招く内容になっています。

現在は次のように記載されています:

> @return {@code true} if this is less than {@code other}.

しかし、このメソッドが実際にチェックしているのは`less than or equal to`です。

**期待される動作**

このステータスが指定されたステータス以下の場合にメソッドがtrueを返すことを正確に反映するように、JavaDocを更新します。

> @return {@code true} if this is less than or equalt to {@code other}.

## コメント

### コメント 1 by yuseogi0218 (2026-02-13)

PRを提出しました: [#5286](https://github.com/spring-projects/spring-batch/issues/5286) 

### コメント 2 by hqqw2h-lgtm (2026-04-04)

この課題に取り組みたいです。'less than or equal to'と正しく記載されるようにJavaDocを修正します。

### コメント 3 by fmbenhassine (2026-08-27)

[#5286](https://github.com/spring-projects/spring-batch/issues/5286) で解決しました
