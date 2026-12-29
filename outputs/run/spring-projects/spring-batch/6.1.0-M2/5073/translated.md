*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 21:59:13に生成されました）*

# RepositoryItemWriterにフラッシュのサポートを追加

**Issue番号**: #5073
**状態**: closed | **作成者**: fmbenhassine | **作成日**: 2025-11-02
**ラベル**: in: infrastructure, type: enhancement, related-to: item-readers-writers
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5073

## 内容


### https://github.com/spring-projects/spring-batch/discussions/5034 での議論

<div type='discussions-op-text'>

<sup>初出の投稿者: **Walnussbaer** 2025年10月17日</sup>
簡単な質問です。そもそもなぜ、`CrudRepository`をベースにした`RepositoryItemWriter`が存在するのでしょうか？

`CrudRepository`は`saveAllAndFlush`メソッドを提供していないため、私には理にかなっているとは思えません。

そのため私から見ると、このItemWriterはSpring Batchのロールバックロジックと互換性がありません。フラッシュが実際のステップの外側で行われる場合、Spring Batchはロールバックすべきタイミングをどのように知るのでしょうか？データベースへのデータのフラッシュで何か問題が発生しても、ライターはすでにリターンしているため、Spring Batchはトランザクションをロールバックしてチャンクを再実行することができません。

これは意図された動作なのでしょうか？それとも私が何か誤解しているのでしょうか？

役立つ回答をいただけるとありがたいです。

また、https://docs.spring.io/spring-batch/docs/4.3.8/reference/html/readersAndWriters.html#itemWriter には次のように記載されています。

_リストを書き出した後、writeメソッドからリターンする前に、必要なフラッシュを実行できます。たとえば、Hibernate DAOに書き込む場合、アイテムごとに1回ずつ、writeを複数回呼び出すことができます。その後、ライターはリターンする前にHibernateセッションのflushを呼び出すことができます。_</div>

## コメント

### コメント 1 by fmbenhassine (2025-11-02)

フラッシュはコミット中に行われます。そして確かに、コミットが失敗するとOLFEがスローされ、状態が破損します（これについては古くからの既知の課題があります。[#1826](https://github.com/spring-projects/spring-batch/issues/1826) を参照してください。何年も前に https://github.com/spring-projects/spring-batch/pull/591#issuecomment-805046582 で修正を試みましたが、チャンク指向ステップの現在の実装は更新が容易ではなかったため断念しました。[#3950](https://github.com/spring-projects/spring-batch/issues/3950) を参照してください）。

ドキュメントに記載されているとおり、推奨されるのはライター内でフラッシュを実行することです（https://github.com/spring-projects/spring-batch/issues/1826#issuecomment-566286912 も参照してください）。たとえば、`JpaItemWriter`は[そのようにしています](https://github.com/spring-projects/spring-batch/blob/4fd95415a2392be12e095e00da3aae606a6709fe/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/database/JpaItemWriter.java#L107)し、`RepositoryItemWriter`もそうすべきです。したがって、あなたの懸念はもっともであり、`org.springframework.data.jpa.repository.JpaRepository#saveAllAndFlush(Iterable<S> entities)`のような、`saveAllAndFlush`メソッドを持つインターフェースを使用するように更新する必要があると思います。

### コメント 2 by DragonFSKY (2026-06-24)

課題を確認していただきありがとうございます。まだ誰も取り組んでいないようでしたら、喜んでお手伝いします。

`RepositoryItemWriter`は現時点でJPA固有のものではないため、私の最初の直感としては、既存の`CrudRepository`の契約を維持したいと考えています。この互換性を維持するほうがよいでしょうか？それとも、`JpaRepository`のようなインターフェースに移行すべきでしょうか？

もう1つ質問があります。`methodName`が設定されている場合、フラッシュはそのメソッドに任せるべきでしょうか？それとも、ライターがその後にフラッシュを試みるべきでしょうか？

方向性が明確になりましたら、喜んで取り組みます。

### コメント 3 by fmbenhassine (2026-09-11)

`RepositoryItemWriter`は`CrudRepository`ベースのまま維持し（`JpaRepository`には限定せず）、アイテムをフラッシュする2つの方法を追加することで解決しました。

1. `setMethodName`は、アイテム単位のメソッドだけでなく、チャンク全体を対象とするメソッドもサポートするようになりました。指定されたメソッドが単一の`Iterable`引数を受け取る場合（例: `JpaRepository#saveAllAndFlush(Iterable)`）、アイテムごとに1回ずつではなく、チャンク全体を渡して1回だけ呼び出されます。そのため、JPAユーザーはサブクラス化することなく`writer.setMethodName("saveAllAndFlush")`と記述できるようになりました。
2. `save`と`flush`が別々の操作であるリポジトリ向けに、新しいprotectedの`flush()`フック（デフォルトでは何もしない）が、チャンクの書き込み後に呼び出されます。サブクラスはこれをオーバーライドして、リポジトリをフラッシュできます。これをサポートするため、リポジトリのフィールドはprotectedになりました。
