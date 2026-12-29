*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 22:54:33に生成されました）*

# reader/writerの名前のデフォルトをbean名にする

**Issue番号**: #5149
**状態**: closed | **作成者**: joshlong | **作成日**: 2025-12-08
**ラベル**: in: infrastructure, type: feature
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5149

## 内容

Spring Batchが特定の永続化メカニズムに縛られなくなり、デフォルトが実際にresourcelessになった今、名前についても何らかの妥当なデフォルトを提供できないでしょうか？

たとえば、`StepBuilder`と`JobBuilder`はどちらも名前を指定せずに使用できます（これはとても気に入っています！）が、`FlatFileItemBuilder`のような一部のビルダーではそれができません。

```
Caused by: org.springframework.beans.BeanInstantiationException: Failed to instantiate [org.springframework.batch.infrastructure.item.file.FlatFileItemReader]: Factory method 'reader' threw exception with message: A name is required when saveState is set to true.
```

ビルダーのアサーションを削除し、生成される`FlatFileItemReader`に`BeanNameAware`を実装させて、名前が明示的に指定されていない場合はbean名をデフォルトにできるようにすれば、便利だと思います。利用者は独自の名前を指定でき、指定しない場合は妥当なデフォルトが得られます。

## コメント

### コメント 1 by therepanic (2025-12-09)

こんにちは、Josh @joshlong。このアイデアが気に入りました。ビルダーで常に名前を指定したいわけではないので、これは状況を改善する賢い方法です。これに対するパッチを大まかにまとめました。PTAL

### コメント 2 by fmbenhassine (2026-09-16)

これを調べたところ、この仕組みはすでに存在していることがわかりました。`ItemStreamSupport`（フレームワーク内のすべての`ItemStreamReader`/`ItemStreamWriter`の共通の祖先）はすでに`BeanNameAware`を実装しており、コンストラクタで名前のデフォルトを短いクラス名に設定し、`setBeanName(String)`でそのデフォルトをSpringのbean名で上書きします（6.0で追加）。そのため、すべてのreader/writerは、Springのbeanとして公開されれば、すでに妥当なデフォルト名を持っています。

> ビルダーのアサーションを削除し

これこそが実際のギャップであり、見た目よりも範囲は限定的です。いくつかのビルダー（コンポーネント自体ではありません）が、ビルダーのローカルな`name`フィールドを使用して、より厳格で冗長な独自のチェック`Assert.hasText(name, "A name is required when saveState is set to true")`を追加しています。このフィールドは、`.name(...)`を呼び出さない限り`null`です。このチェックはreader/writerが構築される前に実行されるため、`ItemStreamSupport`/bean名によってデフォルトが設定される機会がありません。

正しい修正は、影響を受けるビルダーからその冗長なアサーションを削除することだけであり、新しいインターフェースの実装はどこにも必要ありません。
