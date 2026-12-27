*（このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.6)によって2026年12月27日 19:38:02に生成されました）*

# 非同期処理エラーの扱い方をドキュメント化する

**Issue番号**: #833
**状態**: closed | **作成者**: spring-projects-issues | **作成日**: 2018-11-13
**ラベル**: in: documentation, type: enhancement
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/833

## 内容

**[Mahmoud Ben Hassine](https://jira.spring.io/secure/ViewProfile.jspa?name=mbenhassine)** さんが **[BATCH-2773](https://jira.spring.io/browse/BATCH-2773?redirect=false)** を起票し、次のようにコメントしました

[PR 366](https://github.com/spring-projects/spring-batch/pull/366#issuecomment-437273137) で議論したとおり、`AsyncItemProcessor`を使用する場合に処理エラーをリッスンする方法を説明するよう、リファレンスドキュメントを更新する必要があります。なお、javadocには `ItemProcessListener.onProcessError(Object, Exception) will not be called` と記載されていますが、[こちら](https://github.com/spring-projects/spring-batch/pull/366#issuecomment-436929835)の例で説明されているように、この要件に対処する方法がドキュメントで示されると非常に良いと思います。


---

**影響を受けるバージョン:** 4.1.0

**課題リンク:**
- [BATCH-2371](https://jira.spring.io/browse/BATCH-2371) `AsycnItemProcessor`を使用すると`ItemProcessListener.onProcessError()`が呼び出されない


投票数 1、ウォッチャー数 1
