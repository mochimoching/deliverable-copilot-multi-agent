*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 21:57:13に生成されました）*

# トランザクション同期に関するResourcelessTransactionManagerの動作をドキュメント化

**Issue番号**: #5460
**状態**: closed | **作成者**: Youhoseong | **作成日**: 2026-07-13
**ラベル**: in: documentation, type: enhancement
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5460

## 内容

### 質問 / 議論

`ResourcelessTransactionManager`は`AbstractPlatformTransactionManager`を継承しており、同期の設定をオーバーライドしていないため、デフォルトで`SYNCHRONIZATION_ALWAYS`になります。

その結果、トランザクションリソースを一切管理していないにもかかわらず、「トランザクション」を開始すると同期が有効化されます（`setActualTransactionActive(true)` + `initSynchronization()`）。Step/Taskletにこのトランザクションマネージャーを設定してJPAの読み取りを行うと、`EntityManagerFactoryUtils`が`EntityManager`をスレッドにバインドし、スコープ全体で再利用します。

### なぜこれが意外なのか

同じエンティティを再クエリするread-modify-writeループでは、バインドされた共有の`EntityManager`が、一次キャッシュから同じ管理対象インスタンスを返し続けます（クエリは、すでに管理対象となっているエンティティを上書きしません）。書き込みが、DBにコミットする*別の*`@Transactional`（独自の`EntityManager`を持つ）で行われる場合、読み取り用の共有`EntityManager`からはそれらのコミットが決して見えません。そのため、すべてのイテレーションで古い初期値が再び読み取られ、最後の書き込みが勝つことになります（更新の消失、lost update）。

最小限の形は次のとおりです。

```kotlin
// step tx manager = ResourcelessTransactionManager
for (id in ids) {
    val board = repo.findByKey(key)      // shared bound EM -> cached instance (e.g. 15)
    val next  = board.decrement()        // copy
    atomicTx.run { repo.save(next) }     // separate @Transactional/EM -> DB=14
}
// shared read EM still returns 15 next iteration -> all writes collapse to one
```

### 実際の質問

明示的に「リソースレス」とされているマネージャーにおいて、`SYNCHRONIZATION_ALWAYS`は意図的なものでしょうか？何も管理しないトランザクションに対してリソース（JPAの`EntityManager`など）がバインド/再利用されないように、`SYNCHRONIZATION_NEVER`のほうが適切ではないでしょうか？

これが純粋な設定ミスとみなされる場合（つまり「taskletがJPAに触れる場合は`JpaTransactionManager`を使用すること」）、このJPA/EntityManagerのバインドに関する落とし穴について、`ResourcelessTransactionManager`に短いJavadocの警告を追加することは受け入れられるでしょうか？



## コメント

### コメント 1 by byeongdori (2026-07-13)

+1 — これは私が実際に遭遇したことと一致しており、この説明は仕組みを正確に捉えています。
これが単なるユーザーのミスではなく、本物の落とし穴になっている理由は、その名前にあります。`ResourcelessTransactionManager`という名前は、スレッドに何もバインドされないという約束のように読めるため、その下でJPAの読み取りを行っても`EntityManager`が`TransactionSynchronizationManager`に固定されることはないと考えるのは、まったく無理のないことです。しかし、`SYNCHRONIZATION_ALWAYS`を継承しているため、`doBegin`は依然として`actualTransactionActive`の切り替えと`initSynchronization()`を行い、`SharedEntityManagerCreator`は単一のEMをバインドしてスコープ全体で再利用します。そこから先の、古い一次キャッシュ / 更新の消失という動作は完全に無音で発生します。これは最悪の障害モードです。
とはいえ、デフォルトを`SYNCHRONIZATION_NEVER`に切り替えることが明らかに安全だとは思いません。`ALWAYS`になっているのは、おそらく、背後にリソースを持たずに`TransactionSynchronization`コールバックを登録するコード（Batch自体の一部を含む）に対しても、コールバックが実行されるようにするためでしょう。`NEVER`にすると、それらのコールバックがひそかに失われ、ある程度目に見えるJPAの落とし穴を、「自分の`afterCommit`が実行されなかった」という、より気付きにくい落とし穴と引き換えにすることになります。
したがって、Javadocで警告する方法が、費用対効果の面で適切だと思われます。動作は維持しつつ、`SYNCHRONIZATION_ALWAYS`の下ではJPAの読み取りが`EntityManager`をバインドしてスコープ内で再利用することをドキュメント化し、taskletが実際にJPAに触れる場合は、リソースを認識するマネージャー（`JpaTransactionManager`）へ誘導するという方法です。お役に立つようであれば、その注記の文言作成を喜んでお手伝いします。

### コメント 2 by cfcromn (2026-07-13)

こんにちは。現在の同期の動作が意図的なものとみなされるのであれば、Javadocでの明確化にコントリビュートしたいと考えています。

想定されるガイダンスが確認できれば、トランザクション同期によってJPAの`EntityManager`などのリソースが依然としてスレッドにバインドされる可能性があること、そしてステップがJPAにアクセスする場合はリソースを認識するトランザクションマネージャーを使用すべきであることを説明する、的を絞った警告を追加できます。

### コメント 3 by fmbenhassine (2026-11-25)

詳細な説明をありがとうございます。`SYNCHRONIZATION_ALWAYS`はSpring Batch自体が必要としているため、変更しません。`ResourcelessTransactionManager`はステップのデフォルトのトランザクションマネージャーであり、`TaskletStep`や`TransactionAwareBufferedWriter`（`FlatFileItemWriter`）などがトランザクション同期を登録します。`SYNCHRONIZATION_NEVER`にした場合、`TaskletStep`が`Transaction synchronization is not active`で失敗すること、また`FlatFileItemWriter`がロールバックされたチャンクの行を保持したままになることを確認しました。

古い値の読み取りは、このマネージャーではなく、JPAの`EntityManager`のスコープの決まり方に起因するものです。代わりに`JpaTransactionManager`を使用しても、同じように古い値が読み取られます。書き込みが別のトランザクションでコミットされる限り、ループは同じキャッシュされた値を読み取ります。したがって、トランザクションマネージャーを切り替えても、この問題は解決しません。読み取りと書き込みを同じトランザクションで行うか（そうすれば同じ`EntityManager`から更新が見えます）、書き込みを別のトランザクションのままにする必要がある場合は、読み取りを独自の短いトランザクションで行い（または永続化コンテキストをクリア/リフレッシュし）、各読み取りが新しい`EntityManager`から始まるようにしてください。

`ResourcelessTransactionManager`には現在Javadocがないため、次の内容をドキュメント化するPRを歓迎します。すなわち、リソースを一切管理せず、何もロールバックしないこと、意図的に同期を有効なままにしていること、そしてそのスコープにバインドされたリソース（`EntityManager`など）はチャンクまたはtasklet全体にわたって存続することです。
