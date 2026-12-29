## 課題概要

`JdbcPagingItemReader` と `JpaPagingItemReader` が内部で使うリスト `results` を、`CopyOnWriteArrayList` から `ArrayList` に置き換える改善です（[#5112](https://github.com/spring-projects/spring-batch/issues/5112)、変更は [PR #5113](https://github.com/spring-projects/spring-batch/pull/5113)）。

issue には「バグの説明」という見出しがありますが、本文に「機能的なバグではありません」と明記され、ラベルも `type: enhancement` です。そのため、この要約でも不具合修正ではなく改善として扱います。報告時の環境は Spring Batch 6.0.0 / Java 21 です。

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

- 差分の範囲では公開 API や設定項目に変更はなく、アップグレード時に利用者側のコード修正が必要になる要素は見当たりません。
- ページ取得時の不要なコピーは減りますが、効果は限定的と考えられます。入力にベンチマーク結果はなく、バッチ全体の大幅な高速化を期待する変更ではありません。

## 原因

すでにロックで保護されている `results` に、さらにスレッドセーフなコレクションを使っていたことが原因です。

親クラスの `AbstractPagingItemReader#doRead()` は、内部ロックでアクセスを直列化しています。

```java
this.lock.lock();
try {
    ...
} finally {
    this.lock.unlock();
}
```

このため `results` への並行アクセスは起こらず、`CopyOnWriteArrayList` を使っても、書き込み時のコピーコストだけが余分にかかります。

なお、issue ではページングリーダーを「厳密にシングルスレッド」と表現しています。これは、ロックによって `results` を操作するスレッドが同時に1つに限られるという意味と解釈でき、マルチスレッドステップで使えないという趣旨ではないと考えられます。

一方、コメントでは「改善ではあるが、呼び出されるのは `CopyOnWriteArrayList::addAll` だけなので、それほど悪くはない」という指摘もあります。`addAll` は複数の要素をまとめて追加するため、1件ずつ追加する場合と違い、配列のコピーが要素数分は繰り返されないからです。

## 対応方針

両クラスの `doReadPage()` で、`results` に生成するリストを `ArrayList` に変更しています。

| 対象ファイル | `results` の生成（変更前 → 変更後） | import の変更 |
|---|---|---|
| `JdbcPagingItemReader.java` | `new CopyOnWriteArrayList<>()` → `new ArrayList<>()` | `CopyOnWriteArrayList` を削除 |
| `JpaPagingItemReader.java` | `new CopyOnWriteArrayList<>()` → `new ArrayList<>()` | `CopyOnWriteArrayList` を削除し、`ArrayList` を追加 |

変更後の処理は次のとおりです。初回だけリストを生成し、2ページ目以降は `clear()` して再利用する流れは変わりません。

```java
if (results == null) {
    results = new ArrayList<>();
}
else {
    results.clear();
}
```

**issue と差分の整合性**

両クラスとも issue の提案どおりに変更されており、主旨に齟齬はありません。ただし、次の2点を補足します。

- issue のタイトルには「正確性」とありますが、差分に挙動の誤りを直す変更はありません。アクセスパターンに合ったコレクションを選ぶ、という意味合いと推測されます。
- コメントでは呼び出されるのは `addAll` だけとされていますが、差分の前後のコードには `clear()` の呼び出しもあります。対応方針に影響する違いではありません。

**適用バージョン**

マイルストーンは 6.1.0-M2 です。`for: backport-to-6.0.x` ラベルも付いていますが、6.0.x 系へのバックポートが実施されたかどうかは、入力の情報からは確認できません。
