*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 13:15:07に生成されました）*

# リモートチャンキングの実装が同一ジョブの並列実行をサポートしていない

**Issue番号**: #1372
**状態**: closed | **作成者**: spring-projects-issues | **作成日**: 2012-10-18
**ラベル**: type: bug, in: integration, has: votes, has: minimal-example
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/1372

## 内容

**[Tomas Klubal](https://jira.spring.io/secure/ViewProfile.jspa?name=blondak)** が **[BATCH-2228](https://jira.spring.io/browse/BATCH-2228?redirect=false)** を起票し、コメントしました

リモートチャンキングの現在の実装は、同じジョブインスタンスの並列実行(2つの異なるジョブ実行)をサポートしていません。たとえば、同じジョブを異なるパラメータで同時に実行する場合です。これら2つのジョブ実行は、互いの応答メッセージを奪い合ってしまいます。


---

**影響を受けるバージョン:** 3.0.0

**課題リンク:**
- [BATCH-2507](https://jira.spring.io/browse/BATCH-2507) `ChunkMessageChannelItemWriter`の応答チャネルの問題
 (_**「(本課題と)重複している課題」**_)
- [BATCH-2508](https://jira.spring.io/browse/BATCH-2508) `ChunkMessageChannelItemWriter`の応答チャネルの問題
 (_**「(本課題と)重複している課題」**_)


## コメント

### コメント 1 by spring-projects-issues (2012-10-18)

**[Tomas Klubal](https://jira.spring.io/secure/ViewProfile.jspa?name=blondak)** がコメントしました

書き忘れていましたが、Spring Batchはこれをサポートしているため、リモートチャンキングの実装は契約を破っていると考えています


### コメント 2 by spring-projects-issues (2012-11-01)

**[Tomas Klubal](https://jira.spring.io/secure/ViewProfile.jspa?name=blondak)** がコメントしました

このバグを起票した時点では、用語をはっきり理解していませんでした。正しい表現は次のとおりです:「リモートチャンキングの実装は、異なるジョブインスタンスの並列実行をサポートしていない」


### コメント 3 by spring-projects-issues (2014-05-12)

**[Michael Minella](https://jira.spring.io/secure/ViewProfile.jspa?name=mminella)** がコメントしました

設定を見ていないので推測になりますが、これはトランスポート層の設定方法が原因だと思います。Spring Batchには、あるジョブ実行と別のジョブ実行のメッセージをフィルタリングする仕組みはありません。それは、開発者がSpring Integration関連のコンポーネントで設定すべきことです。


### コメント 4 by akashsharma3030 (2023-01-09)

Springのリモートチャンキングジョブを並列実行する際のこの問題に、何か解決策はありますか

### コメント 5 by fmbenhassine (2023-01-12)

@akashsharma3030 

> Springのリモートチャンキングジョブを並列実行する際のこの問題に、何か解決策はありますか

並列実行をサポートするにはステップスコープまたはジョブスコープにする必要がある`MessageChannelPartitionHandler`と同様に([Javadocの注記](https://docs.spring.io/spring-batch/docs/current/api/org/springframework/batch/integration/partition/MessageChannelPartitionHandler.html)を参照)、`ChunkMessageChannelItemWriter`をステップスコープにすることは試しましたか?

この課題に対処して正しく修正するために足りないのは、最小限のサンプルだと思います。再現用のコードをお持ちでしたら、共有していただけると大変助かります。




### コメント 6 by Vanguard-Fx (2023-01-27)

@fmbenhassine この課題は次のスレッドに関連していると思います:
https://stackoverflow.com/a/37334833/16742414

私も同じ問題に直面しています。私のビジネスロジックでは複数のジョブを並列に実行する必要がありますが、同じチャネルを使用すると衝突してしまいます

この問題を含むサンプルプロジェクトをここに作成しました: https://github.com/Vanguard-Fx/SpringBatchRemoteChunking


### コメント 7 by fmbenhassine (2026-06-03)

これは [#4133](https://github.com/spring-projects/spring-batch/issues/4133) と似ているのではないかと思います。そちらでは、`ChunkMessageChannelItemWriter`で`PollableChannel`の代わりに`SubscribableChannel`を使用する必要があります。

両方のクラスに同じ修正を同時に含めるため、6.1で対応する予定です。
