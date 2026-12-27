## 課題概要

`FlatFileItemReaderBuilder` で `comments(String...)` を呼んだ後に `addComment(String)` を呼ぶと、`UnsupportedOperationException` がスローされるバグです（[#5520](https://github.com/spring-projects/spring-batch/issues/5520)）。どちらのメソッドも Javadoc 上は併用できる前提です。

**補足**:
- `FlatFileItemReader` は、`comments` に登録した文字列で始まる行をコメント行として読み飛ばします。`FlatFileItemReaderBuilder` はこの設定を組み立てるためのビルダーです。
- `Arrays.asList` が返すリストは固定サイズです。要素の置き換えはできますが、`add` / `remove` はできません。

再現コード（issue より）:

```java
new FlatFileItemReaderBuilder<Foo>().name("fooReader")
    .resource(resource)
    .comments("@")
    .addComment("+")   // UnsupportedOperationException at AbstractList.add
    ...
```

業務への影響として、`comments(...)` と `addComment(...)` を併用している Reader 設定は、Bean 生成時などビルダーを実行した時点で例外になります。issue の環境は JDK 21 です。

| 呼び出し | 修正前 | 修正後 |
|---|---|---|
| `comments(...)` のみ | 動作する | 動作する |
| `comments(...)` → `addComment(...)` | `UnsupportedOperationException` | 動作する（期待どおり） |

「`addComment(...)` のみ」の動作は入力に記載がないため、表からは省いています。

```plantuml
@startuml
actor 利用者
participant "FlatFileItemReaderBuilder" as B
participant "comments (List)" as L

利用者 -> B : comments("@")
B -> L : Arrays.asList("@")（固定サイズ）
利用者 -> B : addComment("+")
B -> L : add("+")
L --> B : UnsupportedOperationException
note right: 修正後は変更可能な ArrayList のため add が成功する
@enduml
```

## 原因

`comments(String...)` が `Arrays.asList(comments)` の固定サイズリストをそのままフィールドに保持していたためです。後続の `addComment(String)` がそのリストに `List.add` を呼ぶと、`UnsupportedOperationException` になります。

なお、`addComment` の実装本体は diff に含まれていません。「`addComment` が `List.add` を呼ぶ」という点は issue の記述に基づきます。

## 対応方針

PR [#5523](https://github.com/spring-projects/spring-batch/pull/5523) で修正されています。

**本体の変更**（`FlatFileItemReaderBuilder.java`、1 行）:

```java
// 修正前
this.comments = Arrays.asList(comments);
// 修正後
this.comments = new ArrayList<>(Arrays.asList(comments));
```

`comments(...)` が変更可能な `ArrayList` へコピーして保持するため、後から `addComment(...)` で追加できます。

**テストの追加**（`FlatFileItemReaderBuilderTests.java`）:
- `testAddCommentAfterComments` を追加しました。`comments("@")` の後に `addComment("+")` を呼び、`@` と `+` で始まる行が読み飛ばされ、残りの 2 行（`1,2,3` と `4,5,6`）だけが読めることを検証します。
- あわせて著作権表記の年を 2025 から 2026 に更新しています。

**issue と diff の突き合わせ**:
- 「変更可能なリストを保持する」という issue の期待と、diff の `new ArrayList<>(...)` は一致しており、齟齬はありません。
- 「修正とテストを含む PR を出す」という予告と、diff にテストが含まれている点も一致しています。
- issue にある「フィールドのデフォルト値と同様に変更可能なリスト」という記述は、diff にフィールド宣言が含まれないため、diff からは確認できません。

アップグレード時の注意として、このバグは 5.x にも存在するとされています。ラベルには `for: backport-to-6.0.x` が付いていますが、実際にバックポートされたかどうかは入力からは分かりません。回避策が必要な場合は、`comments(...)` に全件を渡す方法が考えられます（推測）。

## バグの発生タイミング

- **バージョン**: issue によると、6.0.x（`main`）と 5.x に存在します。5.x のどのバージョンから発生したかは記載がありません。マイルストーンは 6.1.0-RC1 です。
- **コミット**: issue は [`cb69762`](https://github.com/spring-projects/spring-batch/commit/cb69762) 時点の `main` で確認したと述べています。これは確認時点のコミットであり、バグを混入させたコミットとは限りません。混入コミットは入力に記載がなく、特定できません。
