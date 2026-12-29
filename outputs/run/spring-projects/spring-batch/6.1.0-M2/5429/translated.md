*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 01:47:04に生成されました）*

# 「Registering ItemStream with a Step」の誤った例

**Issue番号**: #5429
**状態**: closed | **作成者**: djechelon | **作成日**: 2026-06-12
**ラベル**: in: documentation, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5429

## 内容

これは**ドキュメントのみ**に関する課題です。

https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/registering-item-streams.html の `Registering ItemStream with a Step` を読んだところ、掲載されている例は私見では誤っていると思います。

このコード例では、実装者は `fileWriterItem1()` と `fileWriterItem2()` を `.stream` として登録し _なければならない_ とされています。その理由は、引用すると次のとおりです。

> 前述の例では、`CompositeItemWriter` は `ItemStream` ではありませんが、その委譲先は両方とも `ItemStream` です

これは、実際には `ItemStreamWriter<T>` を拡張している [CompositeItemWriter](https://github.com/spring-projects/spring-batch/blob/d8447d8bc2de4d44113ad789236e68c065af3f91/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/support/CompositeItemWriter.java#L44) の実装と照らし合わせると、本質的に誤っているように見えます。

[#2043](https://github.com/spring-projects/spring-batch/issues/2043)、[#1419](https://github.com/spring-projects/spring-batch/issues/1419)（実際にはこの課題の重複で、再オープンできません）、[#2740](https://github.com/spring-projects/spring-batch/issues/2740) も参照してください。


ハンドラー自体が `ItemStream` として検出されない場合に、`.stream()` で明示的にリスナーを登録しなければならないと強調している点では、この記事は確かに正しいのですが、コントリビュートできる適切な例を見つけられませんでした。

## コメント

### コメント 1 by HyunWoo9930 (2026-06-17)

こんにちは。この課題に取り組みたいと思います。
ご指摘のとおり、`CompositeItemWriter` は `ItemStreamWriter` を実装しており（したがって `ItemStream` です）、すでに `open`/`update`/`close` を委譲先に伝播しています。そのため、現在の例は誤解を招くものです。ここでは、委譲先を手動で登録する必要は実際にはありません。
意図された概念（自動検出されない間接的なストリームは明示的に登録しなければならない）を引き続き示せる最小限の修正は、例を `ClassifierCompositeItemWriter` に切り替えることです。このクラスは `ItemWriter` のみを実装し（`ItemStream` は実装していません）、委譲先のライフサイクルを管理しません。この場合、委譲先のライターは本当に `.stream()` で登録しなければなりません。
この方向性でよろしいでしょうか？よろしければ、該当ページの Java と XML の両方の例を更新する PR を作成します。

### コメント 2 by HyunWoo9930 (2026-06-17)

PR を作成しました：https://github.com/spring-projects/spring-batch/pull/5431

### コメント 3 by fmbenhassine (2026-08-26)

@djechelon よい指摘です！この課題を報告していただきありがとうございます。

@HyunWoo9930 の提案どおりに例を `ClassifierCompositeItemWriter` に切り替えることで、本文とサンプルの整合性が取れます。
