*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 22:48:21に生成されました。*

# パフォーマンスと正確性のためにJdbcPagingItemReaderとJpaPagingItemReaderのCopyOnWriteArrayListをArrayListに置き換える

## 課題概要

`JdbcPagingItemReader` と `JpaPagingItemReader` が内部で使うリスト `results` を、`CopyOnWriteArrayList` から `ArrayList` に置き換える改善です（[#5112](https://github.com/spring-projects/spring-batch/issues/5112)、変更は [PR [#5113](https://github.com/spring-projects/spring-batch/issues/5113)](https://github.com/spring-projects/spring-batch/pull/5113)）。

issue には「バグの説明」という見出しがありますが、本文に「機能的なバグではありません」と明記され、ラベルも `type: enhancement` です。そのため、この要約でも不具合修正ではなく改善として扱います。報告時の環境は Spring Batch 6.0.0 / Java 21 です。タイトルに「正確性」とありますが、読み取り結果の誤りを直す変更ではありません。

**用語の補足**

- **ページングリーダー**: DB から1ページ分のデータをまとめて取得し、1件ずつ返す `ItemReader` です。取得した1ページ分を保持するのが `results` です。
- **`CopyOnWriteArrayList`**: 書き込みのたびに内部配列をコピーして、スレッドセーフを実現するリストです。読み取りが多く、書き込みが少ない並行処理に向いています。

**2つのリストの比較**

| 観点 | `CopyOnWriteArrayList`（変更前） | `ArrayList`（変更後） |
|---|---|---|
| リスト単体のスレッド安全性 | あり | なし（必要なら外側で排他制御する） |
| 追加時のコスト | 追加操作のたびに内部配列をコピーする | 容量が足りない場合だけ内部配列を拡張する |
| 今回の用途との相性 | 外側のロックで保護済みのため、利点がない | ロックの内側で使うため、これで十分 |

**`results` が操作されるタイミング**

次の図は、issue の説明と差分をもとに、読み取り処理を簡略化したものです。`results` の操作は、すべてロックの内側で行われます。

```plantuml
@startuml
participant "呼び出し元" as Caller
participant "ページングリーダー\n(doRead)" as Reader
participant "doReadPage" as Page
participant "results" as Results

Caller -> Reader : 1件読み取り
activate Reader
Reader -> Reader : lock.lock()
group ロックの内側（同時に1スレッドのみ）
  opt 次のページの取得が必要な場合
    Reader -> Page : doReadPage()
    activate Page
    alt results が null
      Page -> Results : 新規生成
    else results が生成済み
      Page -> Results : clear()
    end
    Page -> Results : 取得した1ページ分を格納
    Page --> Reader
    deactivate Page
  end
  Reader -> Results : 1件取り出す
  Results --> Reader : アイテム
end
Reader -> Reader : lock.unlock()
Reader --> Caller : アイテム
deactivate Reader
@enduml
```

**業務への影響**

- マルチスレッドステップで使っている場合も、`results` の操作は `doRead()` のロックで保護されるため、この変更でスレッド安全性は下がりません。
- 差分の範囲では公開 API や設定項目に変更はなく、アップグレード時に利用者側のコード修正が必要になる要素は見当たりません。
- ページ取得時の不要なコピーは減りますが、効果は限定的と考えられます。issue や PR の差分にベンチマーク結果は示されておらず、バッチ全体の大幅な高速化を期待する変更ではありません。

## 原因

すでにロックで保護されている `results` に、さらにスレッドセーフなコレクションを使っていたことが原因です。

親クラスの `AbstractPagingItemReader#doRead()` は、内部ロックを使い、同時に1つのスレッドだけが読み取り処理を実行できるようにしています。

```java
this.lock.lock();
try {
    ...
} finally {
    this.lock.unlock();
}
```

このため `results` への並行アクセスは起こらず、`CopyOnWriteArrayList` を使っても、書き込み時のコピーコストだけが余分にかかります。

issue の「シングルスレッド」は、ロックにより `results` を同時に操作するスレッドが1つに限られるという意味と考えられます。

一方、コメントでは「改善ではあるが、呼び出されるのは `CopyOnWriteArrayList::addAll` だけなので、それほど悪くはない」という指摘もあります。`addAll` は複数の要素を1回のコピーでまとめて追加します。1件ずつ追加する場合のように、要素の数だけコピーが発生することはありません。

## 対応方針

`JdbcPagingItemReader` と `JpaPagingItemReader` の `doReadPage()` で、`results` に生成するリストを `CopyOnWriteArrayList` から `ArrayList` に変更しています。

変更後の処理は次のとおりです。初回だけリストを生成し、2ページ目以降は `clear()` して再利用する流れは変わりません。

```java
if (results == null) {
    results = new ArrayList<>();
}
else {
    results.clear();
}
```

**適用バージョン**

マイルストーンは 6.1.0-M2 です。`for: backport-to-6.0.x` ラベルも付いていますが、6.0.x 系へのバックポートが実施されたかどうかは、issue と PR の差分からは確認できません。6.0.x を利用中の場合は、対象バージョンのリリースノートで [#5112](https://github.com/spring-projects/spring-batch/issues/5112) の有無を確認してください。機能的なバグの修正ではないため、この変更だけを理由に急いでバージョンアップする必要性は低いと考えられます。
