*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 13:21:07に生成されました。*

# Spring DataのスクロールAPIを再利用するためのIteratorItemReaderの活用に関するドキュメントを強化

## 課題概要

Spring Data のスクロール API を、Spring Batch の読み込み処理で使えるようにしてほしいという要望です。議論の結果、新しいリーダーは追加せず、**既存の `IteratorItemReader` でスクロール API を再利用するパターンをドキュメント化する**という結論になりました。

ただし、この issue に対応付けられた diff（[PR [#5477](https://github.com/spring-projects/spring-batch/issues/5477)](https://github.com/spring-projects/spring-batch/pull/5477)）の中心は新しいリーダー `PageableItemReader` の追加で、issue の結論とは一致しません。詳細は「対応方針」の「issue の結論と diff の違い」に記載します。

既存の `RepositoryItemReader` の動作は変わらないため、この変更に伴う書き換えは不要と考えられます。大量データをキーセットで読みたい場合は、`IteratorItemReader` と `WindowIterator` の組み合わせが選択肢になります。

| 項目 | 内容 |
|---|---|
| Issue | [#4484](https://github.com/spring-projects/spring-batch/issues/4484)（closed） |
| ラベル | `in: documentation`、`type: enhancement`、`related-to: item-readers-writers`、`for: backport-to-6.0.x` |
| マイルストーン | 6.1.0-M2 |

### 背景

Spring Data Commons 3.1 で[スクロール](https://docs.spring.io/spring-data/data-commons/reference/repositories/scrolling.html)が導入されました（[spring-projects/spring-data-commons#2787](https://github.com/spring-projects/spring-data-commons/issues/2787)）。起票者は、大規模データで[パフォーマンス上の利点](https://use-the-index-luke.com/no-offset)がある[キーセットフィルタリング](https://docs.spring.io/spring-data/data-commons/reference/repositories/scrolling.html#repositories.scrolling.keyset)に関心を持っています。

起票者の複数のプロジェクト（Spring Boot 2.7、Batch と JPA）では、カスタムの `AbstractPaginatedItemReader` と QueryDSL の述語（Java コードで組み立てる検索条件）でこの読み方を実現しています。Spring Boot 3 への移行時に述語をスクロール API へ置き換える予定です。Spring Batch に標準的な方法があれば、カスタムリーダーも廃止したいと考えています。

### 用語の補足

| 用語 | 説明 |
|---|---|
| スクロール | 大きな検索結果を、現在位置を起点に少しずつ読み進める方式です。位置の表し方にオフセットとキーセットがあります。 |
| オフセット | 「先頭から N 件を飛ばす」形で位置を指定します。一般に、後ろへ進むほど読み飛ばす行が増えて遅くなりやすい方式です。 |
| キーセット | 「最後に読んだ行のキーより後ろ」という条件で続きを取得します。読み飛ばしが不要なため、大量データで有利です。 |
| `Window` / `WindowIterator` | `Window` はスクロールで取得した1回分の結果です。`WindowIterator` は、複数の `Window` にまたがる要素を連続した `Iterator` として扱えるようにします。 |
| `IteratorItemReader` | 渡された `Iterator` の要素を1件ずつ返す、Spring Batch の既存の `ItemReader` です。 |

### 議論の推移

1. 起票者が、専用リーダーの新設や `RepositoryItemReader` の汎用化を提案（2023-11-10、2024-12-03）
2. メンテナーの fmbenhassine が、`WindowIterator` を `IteratorItemReader` に渡す方法を提案（2025-10-07）
3. 新しいリーダーは作らず、ドキュメントで紹介することに合意（2026-08-02、2026-08-17）

## 原因

バグではなく、機能要望から始まったドキュメント強化の issue です。要望の背景には次の2点があります。

- **`RepositoryItemReader` がスクロールの受け皿に向かない**: `RepositoryItemReader` は `PagingAndSortingRepository` と強く結合しています。一方、スクロールは任意の `Repository` で動作する想定です。メンテナーも、スクロールとページネーションは別物だと説明しています。
- **既存機能で対応する方法が案内されていなかった**: `IteratorItemReader` と `WindowIterator` を組み合わせれば実現できそうですが、このパターンはリファレンスドキュメントで紹介されていませんでした。

## 対応方針

### issue 上の結論

`WindowIterator` を `IteratorItemReader` に渡します。オフセットとキーセットのどちらでも使えると説明されています。次のコードはメンテナーがコメントで示した提案例です（動作確認の結果は issue に記載されていません）。

```java
interface UserRepository extends Repository<User, Long> {

  Window<User> findFirst10ByLastnameOrderByFirstname(String lastname, KeysetScrollPosition position);
}

WindowIterator<User> users = WindowIterator.of(position -> repository.findFirst10ByLastnameOrderByFirstname("Doe", position)).startingAt(ScrollPosition.keyset());

// Leverage Spring Batch's IteratorItemReader
IteratorItemReader<User> userItemReader = new IteratorItemReader<>(users);
```

処理の流れは次のとおりです（上の例をもとに簡略化した概念図です）。

```plantuml
@startuml
participant "Step" as Step
participant "IteratorItemReader" as Reader
participant "WindowIterator" as Iter
participant "Repository" as Repo

loop 要素がなくなるまで
  Step -> Reader : read()
  Reader -> Iter : 次の要素を要求
  opt 手元の Window を読み終えた場合（初回を含む）
    Iter -> Repo : 現在の位置を渡して検索
    Repo --> Iter : 次の Window
  end
  Iter --> Reader : 要素
  Reader --> Step : アイテム1件
end
Step -> Reader : read()
Reader --> Step : null（読み込み終了）
@enduml
```

ドキュメントについては、次の変更案が示されています。

- [既存サービスの再利用](https://docs.spring.io/spring-batch/reference/readers-and-writers/reusing-existing-services.html)のページ名を `Reusing Existing Services` から `Reusing Existing Services and APIs` に変更する
- `ItemReaderAdapter` によるサービスの再利用と、`IteratorItemReader` による API の再利用の2つのサブセクションを設ける

### diff の変更内容

diff では、`RepositoryItemReader` の型安全な代替として、6.1 の新機能 `PageableItemReader` が追加されています。

- **リーダー本体**: `PageableItemReader` は、`Pageable` を受け取って `Slice` を返す関数でデータを読み込みます。`Slice` は Spring Data の1ページ分の結果を表す型です。`RepositoryItemReader` はメソッド名を文字列で指定してリフレクションで呼び出しますが、こちらはメソッド参照やラムダを渡すため、コンパイル時に検査できます。
- **ビルダー**: `PageableItemReaderBuilder` を追加しました。`query` は必須です。`pageSize` の既定値は 10、`sort` の既定値はソートなしです。
- **既存クラス**: `RepositoryItemReader` と `RepositoryItemReaderBuilder` は Javadoc の整備のみで、動作は変わりません。
- **サンプル・ドキュメント・テスト**: JPA のサンプル `JpaPageableJobConfiguration`、リファレンスの解説（`appendix.adoc`、`item-reader-writer-implementations.adoc`、`whatsnew.adoc`）、テストも追加されています（既存サンプル `JpaRepositoryJobConfiguration` の処理内容は変わりません）。

`whatsnew.adoc` では、次のように書き方が比較されています。

```java
// before
RepositoryItemReader<Customer> reader = new RepositoryItemReaderBuilder<Customer>()
				.repository(customerRepository)
				.methodName("findAll")
				.sorts(Map.of("id", Sort.Direction.ASC))
				.pageSize(100)
				.name("customerReader")
				.build();

// after
PageableItemReader<Customer> reader = new PageableItemReaderBuilder<Customer>()
				.query(customerRepository::findAll)
				.sort(Sort.by(Sort.Direction.ASC, "id"))
				.pageSize(100)
				.name("customerReader")
				.build();
```

`PageableItemReader` の Javadoc には、次の注意点があります。

- マルチスレッドで使う場合は `saveState`（読み込み位置を `ExecutionContext` に保存するかどうかの設定。既定値は `true`）を `false` にする必要があり、その場合はリスタートできません。
- ページの読み込み中に発生した例外はスキップできません。スキップ上限を超えるまで同じページを読み続けます。
- ページサイズをある程度大きくし、コミット間隔と合わせると性能の向上が見込めます。

### issue の結論と diff の違い

| 観点 | issue の結論 | diff の内容 |
|---|---|---|
| 新しいリーダー | 不要 | `PageableItemReader` を新設 |
| 読み込み方式 | スクロール（`Window`） | ページ番号指定（`PageRequest` と `Slice`） |
| ドキュメント | サービス再利用のページに API 用の節を追加 | 該当ページの変更なし |
| `IteratorItemReader` / `WindowIterator` | 中心的な題材 | 記載なし |

- **issue で合意したドキュメント変更は、この diff にはありません**。
- `PageableItemReader` は、スクロールやキーセットに対応する機能ではありません。
- 合意した変更が別の PR で実施されたか、6.0.x へバックポートされたかは、issue と PR からは分かりません。

### 業務への影響

| 選択肢 | 読み込み方式 | クエリの指定方法 | 向いている場面 |
|---|---|---|---|
| `RepositoryItemReader` | ページ番号指定 | メソッド名（文字列） | 既存の実装をそのまま使う場合 |
| `PageableItemReader`（6.1 以降） | ページ番号指定 | 関数（メソッド参照・ラムダ） | メソッド名の誤りなどをコンパイル時に検出したい場合 |
| `IteratorItemReader` + `WindowIterator` | スクロール（オフセット／キーセット） | 関数（ラムダなど） | 大量データをキーセットで読みたい場合 |

- **スクロールを使いたい場合**: カスタムリーダーを作る前に、`IteratorItemReader` と `WindowIterator` の組み合わせを検討できます。リスタート時に続きから読めるかどうかは issue と PR には記載がないため、必要な場合は事前に検証してください。検証では、ジョブを途中で失敗させて再実行し、前回の続きから読まれるか、先頭から読み直されるかを確認します。
- **`RepositoryItemReader` を使っている場合**: この diff に非推奨化や動作の変更は含まれておらず、6.1 へのアップグレードに伴う書き換えは、この変更に関しては不要と考えられます。
- **`PageableItemReader` への移行を検討する場合**: 移行は任意で、利点はメソッド指定の誤りをコンパイル時に検出できることです。読み込みはページ番号指定のままなので、キーセットのような大量データ向けの効果は期待できません。
