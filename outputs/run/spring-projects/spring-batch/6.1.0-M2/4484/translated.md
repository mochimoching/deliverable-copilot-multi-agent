*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 13:18:50に生成されました）*

# Spring DataのスクロールAPIを再利用するためのIteratorItemReaderの活用に関するドキュメントを強化

**Issue番号**: #4484
**状態**: closed | **作成者**: scordio | **作成日**: 2023-11-10
**ラベル**: in: documentation, type: enhancement, related-to: item-readers-writers, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/4484

## 内容

Spring Data Commons 3.1で[スクロール](https://docs.spring.io/spring-data/data-commons/reference/repositories/scrolling.html)の概念が導入されました(spring-projects/spring-data-commons#2787)。私は特に、大規模なデータセットで[パフォーマンス上の利点](https://use-the-index-luke.com/no-offset)がある[キーセットフィルタリング](https://docs.spring.io/spring-data/data-commons/reference/repositories/scrolling.html#repositories.scrolling.keyset)を使用したスクロールに関心があります。

この概念に対応したアイテムリーダーがあると嬉しいです。

私が判断できる限りでは、`RepositoryItemReader`は`PagingAndSortingRepository`と強く結合しています。スクロールは任意の`Repository`で動作することが想定されているため、拡張は正しい方向性ではないように思われます。

そのため、私の提案は、新しい`ItemReader`、たとえば`ScrollingRepositoryItemReader`のようなものを導入することです。

このアイデアが受け入れられた場合は、喜んでPRに取り組みます。

私の具体的なユースケースは次のとおりです。まだSpring Boot 2.7を使用しているBatchとJPAベースの複数のプロジェクトでは、現在、キーセットフィルタリングに基づくスクロールを、QueryDSLの述語を使用するSpring Data JPAリポジトリを基盤としたカスタムの`AbstractPaginatedItemReader`によって実現しています。Spring Boot 3へのアップグレード後、QueryDSLの述語はSpring DataのスクロールAPIに置き換えられる予定です。同じ結果を達成する慣用的な方法をSpring Batchが提供してくれるなら、カスタムのアイテムリーダーも喜んで捨てたいと思います。

## コメント

### コメント 1 by scordio (2024-12-03)

新しい`ScrollingRepositoryItemReader`を追加するという以前の提案を再考しています。

既存のコードを壊すことなく、`RepositoryItemReader`を汎用化して新しいスクロールパターンで動作させる方法があるかもしれません。いくつかの新しいセッターと、リーダーが現在の動作とスクロールの動作のいずれかに向けて設定されていることを検証する`afterPropertiesSet`での全体的なチェックを組み合わせることを考えています。

調査して、提案をまとめてみます。

### コメント 2 by fmbenhassine (2025-10-07)

この機能リクエストを作成していただき、ありがとうございます！

> 私が判断できる限りでは、`RepositoryItemReader`は`PagingAndSortingRepository`と強く結合しています。スクロールは任意の`Repository`で動作することが想定されているため、拡張は正しい方向性ではないように思われます。

そのとおりです。

> `RepositoryItemReader`を汎用化して新しいスクロールパターンで動作させる方法があるかもしれません

スクロールはページネーションとは異なるため、私なら専用のリーダーを作成します(1つのものには1つのことをうまくやらせるというunix哲学に従って 😉)。しかし、スクロールの基礎となる`Window`の概念は`WindowIterator`を提供しているので、Spring Batchの既存の`IteratorItemReader`を活用するのはどうでしょうか？Spring Dataの[ドキュメント](https://docs.spring.io/spring-data/data-commons/reference/repositories/scrolling.html#repositories.scrolling.keyset)の例に基づくと、次のようになります：

```java
interface UserRepository extends Repository<User, Long> {

  Window<User> findFirst10ByLastnameOrderByFirstname(String lastname, KeysetScrollPosition position);
}

WindowIterator<User> users = WindowIterator.of(position -> repository.findFirst10ByLastnameOrderByFirstname("Doe", position)).startingAt(ScrollPosition.keyset());

// Leverage Spring Batch's IteratorItemReader
IteratorItemReader<User> userItemReader = new IteratorItemReader<>(users);
```

これは、オフセットと(あなたが関心を持っている)キーセットフィルタリングの両方で動作します。どう思いますか？

### コメント 3 by scordio (2026-08-02)

フィードバックが非常に遅くなってしまい申し訳ありません、@fmbenhassine 😅 

まさにそのとおりで、提供していただいた例のように`IteratorItemReader`を使えばうまく機能しそうなので、新しいリーダーは必要なさそうです。

このパターンをリファレンスドキュメントのどこか、たとえば[FAQ](https://docs.spring.io/spring-batch/reference/faq.html)で紹介するのは意味があると思いますか？そうでなければ、この課題を単にクローズしていただいても構いません。

### コメント 4 by fmbenhassine (2026-08-17)

問題ありません！はい、そのAPI再利用のパターンをドキュメント化するのは素晴らしいと思います。

`ItemReaderAdapter`を通じた[サービスの再利用](https://docs.spring.io/spring-batch/reference/readers-and-writers/reusing-existing-services.html)に関するセクションがあるので、`IteratorItemReader`を通じたAPI(Spring Dataの`Window`や`WindowIterator`、またはイテレーターを提供する任意のAPIなど)の再利用に関するセクションを追加できると思います。メインページの名前を`Reusing Existing Services`から`Reusing Existing Services and APIs`に変更し、サービス用とAPI用の2つのサブセクションを設けることができるでしょう。

この課題をドキュメントの機能強化に変更します。PRでの貢献を歓迎します。そうでなければ、私がこの変更を担当します。

### コメント 5 by scordio (2026-08-29)

対応していただきありがとうございます、@fmbenhassine！
