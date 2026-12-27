*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 22:45:42に生成されました）*

# トランザクションのロールバック時にStepのExecutionContextが更新される

**Issue番号**: #1145
**状態**: closed | **作成者**: spring-projects-issues | **作成日**: 2015-12-04
**ラベル**: type: bug, in: core, has: minimal-example, related-to: transaction-management, for: backport-to-6.0.x
**マイルストーン**: 6.1.0
**URL**: https://github.com/spring-projects/spring-batch/issues/1145

## 内容

**[Daniel Stuckert](https://jira.spring.io/secure/ViewProfile.jspa?name=danielstuckert)** が **[BATCH-2457](https://jira.spring.io/browse/BATCH-2457?redirect=false)** を起票し、コメントしました

チャンク形式のステップで例外がスローされ、アイテムの処理中に実行コンテキストが更新されていた場合、実行コンテキストが更新されてしまいます。これは、処理済みアイテムに関する情報がコンテキストに格納されている場合に問題となります。ビジネストランザクションはロールバックされ、アイテムはデータベースにコミットされていませんが、実行コンテキストにはロールバックが反映されません。

期待される動作は、実行コンテキストがロールバックされることです。

問題を再現するには、添付のテストを実行してください。

read-count と write-count にも同様の問題があります。トランザクションがロールバックされた場合に、これらも更新されてしまいます。


---

**影響を受けるバージョン:** 3.0.5

**添付ファイル:**
- [batch-execution-context-test.zip](https://jira.spring.io/secure/attachment/23231/batch-execution-context-test.zip) (_14.13 kB_)
