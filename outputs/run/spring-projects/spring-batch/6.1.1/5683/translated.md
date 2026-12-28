*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 00:50:05に生成されました）*

# チャンク指向ステップにおけるリトライのトランザクション動作をドキュメント化する

**Issue番号**: #5683
**状態**: closed | **作成者**: danielzeliazkow | **作成日**: 2026-11-26
**ラベル**: in: documentation, type: enhancement, status: for-internal-team, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5683

## 内容

[#5509](https://github.com/spring-projects/spring-batch/issues/5509) のフォローアップです。6.0.6 以降、このようなステップは COMPLETED を報告せずに失敗するようになり、これによって暗黙のデータ損失は修正されています。しかし、その背後にある動作の変更は依然として残っており、ドキュメント化されていません。

**変更点**

同じ設定でも、2 つのエンジンで動作が異なります。例: `JpaTransactionManager` を使用した `.faultTolerant().retry(OptimisticLockException.class).retryLimit(3)`。

- **5.x、および非推奨の `chunk(int, PlatformTransactionManager)` ビルダー:** 書き込みが失敗すると、チャンクがロールバックされ、**新しい**トランザクションで再実行されます。一時的な競合からは回復します。
- **`ChunkOrientedStep`:** リトライは、**同じ**チャンクトランザクション内でライターを再度呼び出します。
  - JPA のフラッシュが失敗した後、そのトランザクションは rollback-only になります。既存のトランザクションに参加する `@Transactional` の境界を越えて例外が伝播した場合も、同じことが起こります。
  - そのため、どのリトライ試行も決してコミットできず、ステップは失敗します。
  - ドキュメントに記載されている例の `DeadlockLoserDataAccessException` にも、ほとんどのデータベースで同じ問題があります。

**ドキュメント**

- 6.0 の移行ガイドと「What's new」には、リトライが Spring Retry ではなく Spring Framework 7 に基づくようになったことしか書かれていません。
- [リトライのページ](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/retry-logic.html)には、トランザクションについて何も書かれていません。
- [スキップのページ](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/configuring-skip.html)だけが、スキャンではアイテムが新しいトランザクションで再試行されること、および JPA のフラッシュの失敗がトランザクションを使用不能にすることを説明しています。

**回避策**

このような例外を、リトライ可能ではなくスキップ可能として宣言します。すると、スキャンが各アイテムを新しいトランザクションで再試行します。これにより、試行回数はアイテムごとに N 回ではなく 1 回になります。

**要望**

トランザクションが rollback-only の場合に、リトライがロールバックして新しいトランザクションで再試行するようにする（デフォルトで、またはオプトインとして）か、少なくともこのことをリトライのページと移行ガイドに記載してください。

**環境:** Spring Batch 6.0.6、Spring Framework 7.0.11、Hibernate 7。

**再現コード:** [#5509](https://github.com/spring-projects/spring-batch/issues/5509) を参照

## コメント

### コメント 1 by fmbenhassine (2026-11-27)

詳細な報告をありがとうございます、@danielzeliazkow さん。

5.x では、リトライ機能は Spring Retry のステートフルリトライの上に構築されていました。書き込みが失敗すると、チャンクがロールバックされ、新しいトランザクションで再実行されていました。6.x では、リトライは Spring Framework 7 のコアリトライ機能に基づいており、これはステートレスです。そのため、`ChunkOrientedStep` は同じチャンクトランザクション内でライターを再度呼び出します。今のところ、このリトライモデルを変更する予定はありません。

これがドキュメント化されていないというご指摘はそのとおりです。リトライのページのドキュメントを更新し、移行ガイドに注記を追加して、以下を説明します。
- リトライは同じチャンクトランザクション内でライターを再度呼び出すため、失敗後もそのトランザクションが使用可能な場合にのみ役立ちます
- トランザクションを rollback-only としてマークする失敗（たとえば、今回のケースのような JPA のフラッシュの失敗）や、データベースにトランザクションを中断させる失敗は、その場でのリトライでは回復できません。このような例外はスキップ可能として設定するのが適切な方法です
- ステップがロールバックしてリトライまたはスキップを適用できるように、書き込みによってスローされた例外を握りつぶしてはなりません

また、リトライのページにある古くなった `DeadlockLoserDataAccessException` の例も更新します。この例外は、すべてのデータベースでその場でのリトライができるわけではありません。

調査中に、`retry` + `skip` が説明どおりに回復しないケースを 1 つ見つけました。Hibernate の JDBC バッチ処理を使用している場合、リトライされた書き込みは、失敗が確定しているトランザクション上で例外をスローせずに戻ります。そのため、リトライが上限に達することはなく、スキップも作動しません。これはドキュメントの問題ではなくバグであるため、追跡用に [#5686](https://github.com/spring-projects/spring-batch/issues/5686) を作成しました。
