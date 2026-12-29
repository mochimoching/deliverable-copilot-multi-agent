*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 01:48:53に生成されました。*

# 「Registering ItemStream with a Step」の誤った例

## 課題概要

Spring Batch リファレンスの [Registering ItemStream with a Step](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing/registering-item-streams.html) に掲載されたコード例と説明が、実際のクラスの実装と矛盾していたという課題です。**ドキュメントのみの課題**であり、ライブラリの動作は変わりません。

このページは、委譲先のライターを `.stream()` で `Step` に明示登録する方法を説明しています。修正前は `CompositeItemWriter` を例に使っていました。これは複数のライターを束ね、同じアイテムを各ライター（委譲先）に順番に書き込ませるライターです。ページでは「`CompositeItemWriter` は `ItemStream` ではないが、委譲先は両方とも `ItemStream` なので、明示的な登録が必要」と説明していました。しかし、実際の [`CompositeItemWriter`](https://github.com/spring-projects/spring-batch/blob/d8447d8bc2de4d44113ad789236e68c065af3f91/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/support/CompositeItemWriter.java#L44) は `ItemStreamWriter<T>` を実装しており、`ItemStream` に該当します。

**`ItemStream` とは**: ファイルなどのリソースの開閉と、リスタートに必要な状態の保存を担うインターフェースです。`open`／`update`／`close` の 3 つのメソッドを持ち、`Step` の実行に合わせて呼び出されます。

**自動登録と明示登録**: `Step` に直接設定したリーダーやライターが `ItemStream` であれば、フレームワークが自動的に登録します。一方、別のライターの内側にある委譲先は、`Step` からは直接見えません。外側のライターが自分の `open`／`update`／`close` の中で委譲先の同じメソッドも呼び出す（伝播する）場合を除き、明示登録が必要です。

2 つのライターの違いは次のとおりです。`ClassifierCompositeItemWriter` は、分類ルールに応じてアイテムごとに書き込み先を振り分けるライターです。

| 項目 | `CompositeItemWriter` | `ClassifierCompositeItemWriter` |
|---|---|---|
| `ItemStream` か | はい（`ItemStreamWriter` を実装） | いいえ（`ItemWriter` のみを実装） |
| 委譲先への `open`／`update`／`close` の伝播 | する | しない |
| `ItemStream` である委譲先の `.stream()` 登録 | 本来は不要 | 必要 |

※ `ClassifierCompositeItemWriter` の性質は、issue のコメントと修正後のドキュメントの説明に基づきます。

```plantuml
@startuml
participant "Step" as S
participant "CompositeItemWriter" as C
participant "ClassifierCompositeItemWriter" as CC
participant "委譲先ライター\n(ItemStream)" as D

== CompositeItemWriter の場合（委譲先の登録は不要） ==
S -> C : open / update / close
C -> D : open / update / close を伝播

== ClassifierCompositeItemWriter の場合（委譲先の登録が必要） ==
note over S, D : .stream() で委譲先を Step に登録しておく
S -> D : open / update / close を直接呼び出す
S -> CC : write
CC -> D : 分類結果に応じて write
@enduml
```

**業務への影響**: 今回の修正に伴うアプリケーションの変更は不要です。ただし、自分の `Step` 定義については次の点を確認しておくとよいでしょう。

- `CompositeItemWriter` を使っている場合、旧ドキュメントの例にならった委譲先の `.stream()` 登録は、本来は不要です。新しく書く `Step` では登録を省けます。既存の登録は、今回の修正を理由に急いで外す必要はありません。
- `ClassifierCompositeItemWriter` を使っている場合、`ItemStream` である委譲先が `.stream()`（XML では `<streams>`）で登録されているかを確認してください。登録が漏れると委譲先の `open`／`update`／`close` が呼ばれません。そのため、ファイルが開かれずに書き込みが失敗したり、リスタートに必要な状態が保存されなかったりします。

## 原因

例に選ばれたクラスが、説明したい内容に合っていなかったことが原因です。

このページが伝えたいのは「自動検出されない間接的なストリームは、明示的に登録しなければならない」という点です。しかし、例に使われた `CompositeItemWriter` は、前述のとおり明示登録が必要なケースに当てはまりません。

なお、明示登録が必要な場合があるという説明自体は正しいと、issue の報告者も認めています。

## 対応方針

例に使うライターを、`ItemStream` ではない `ClassifierCompositeItemWriter` に差し替えます。この案は issue のコメントで HyunWoo9930 氏が提案し、[PR [#5431](https://github.com/spring-projects/spring-batch/issues/5431)](https://github.com/spring-projects/spring-batch/pull/5431) として作成したものです。fmbenhassine 氏も、これで本文とサンプルの整合性が取れると賛同しています。

変更されたのは `registering-item-streams.adoc` の 1 ファイルで、Java と XML の例、解説文のライターがいずれも `ClassifierCompositeItemWriter` に置き換えられました。

修正後の Java 例の要点は次のとおりです。

```java
.reader(itemReader())
.writer(classifierCompositeItemWriter())
.stream(fileItemWriter1())
.stream(fileItemWriter2())
```

`.stream(...)` や XML の `<streams>` による登録部分は変更されていません。ライターだけを差し替えることで、「ライター自体は `ItemStream` ではないため、委譲先の登録が必要」という説明と例が一致するようになりました。

**issue 本文と diff の齟齬**: 修正内容に関する実質的な齟齬はありません。表記の違いとして、issue 本文では委譲先のメソッド名が `fileWriterItem1()`／`fileWriterItem2()` となっていますが、diff では `fileItemWriter1()`／`fileItemWriter2()` です。この要約では diff の表記に合わせています。

**関連 issue**: [#2043](https://github.com/spring-projects/spring-batch/issues/2043)、[#1419](https://github.com/spring-projects/spring-batch/issues/1419)（報告者によると、本課題と重複する issue）、[#2740](https://github.com/spring-projects/spring-batch/issues/2740)

## バグの発生タイミング

- **バグの発生した Spring Batch のバージョン**: 入力情報からは特定できません。
- **バグが発生したコミット**: 入力情報からは特定できません。そのため、リンクも記載していません。

参考として、修正先のマイルストーンは 6.1.0-M2 です。`for: backport-to-6.0.x` ラベルも付いているため、6.0.x 系へのバックポートも予定されているとみられますが、実施状況は入力情報からは確認できません。
