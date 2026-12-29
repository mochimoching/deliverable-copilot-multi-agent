*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 22:01:29に生成されました。*

# RepositoryItemWriterにフラッシュのサポートを追加

## 課題概要

Spring Data のリポジトリ経由でデータを書き込む `RepositoryItemWriter` に、**チャンクの書き込み直後にフラッシュする手段がない**という課題です。発端は [Discussion 5034](https://github.com/spring-projects/spring-batch/discussions/5034) での質問です。`CrudRepository` には `saveAllAndFlush` がないため、ライターのリターン後に書き込みエラーが起きると、Spring Batch はロールバックやチャンクの再実行を判断できないのではないか、という内容でした。

**用語の補足**

- **フラッシュとコミット**: フラッシュは、JPA などがメモリ上に溜めた変更を SQL としてデータベースに送る操作です。コミットはトランザクションを確定する操作で、フラッシュ済みの変更もコミットまではロールバックできます。
- **`write` とコミットの順序**: ライターの `write` は、チャンクのトランザクションがコミットされる前に呼ばれます。
- **`CrudRepository` と `JpaRepository`**: `CrudRepository` は、特定のデータストアに依存しない Spring Data の基本インターフェースです。`JpaRepository` は JPA 向けで、`flush` や `saveAllAndFlush` を備えています。

### 業務への影響

JPA のリポジトリを `RepositoryItemWriter` に渡しているジョブが主な対象です。6.1 に上げても既定の動作は変わらず、フラッシュするには `setMethodName` の指定か `flush()` のオーバーライドが必要です。

JPA のリポジトリを使う場合、制約違反などのエラーは、`write` の中ではなくコミット時のフラッシュで初めて表面化することがあります。メンテナーの説明では、コミットが失敗すると、楽観的ロックの例外（原文では OLFE。`OptimisticLockingFailureException` の略と思われます）がスローされます。あわせて「状態が破損する」とも説明されていますが、何の状態かは issue 本文に明記されていません。これは [#1826](https://github.com/spring-projects/spring-batch/issues/1826) で以前から知られている課題です。

次の図は、フラッシュのタイミングの違いを表したものです。「変更後」の流れになるのは、後述する2つの手段のどちらかを使った場合に限ります。

```plantuml
@startuml
participant "チャンク指向ステップ" as Step
participant "RepositoryItemWriter" as Writer
participant "リポジトリ" as Repo
participant "トランザクションマネージャー" as Tx
database "DB" as DB

== 変更前（コミット時にフラッシュ） ==
Step -> Writer : write(chunk)
Writer -> Repo : saveAll(chunk)
Repo --> Writer
Writer --> Step : 正常にリターン
Step -> Tx : コミットを依頼
Tx -> DB : フラッシュ（SQL送信）
DB --> Tx : エラー
Tx --> Step : コミット失敗
note over Step, Writer : ライターは既にリターン済み

== 変更後（フラッシュの手段を使った場合） ==
Step -> Writer : write(chunk)
Writer -> Repo : 保存とフラッシュ
Repo -> DB : フラッシュ（SQL送信）
DB --> Repo : エラー
Repo --> Writer : 例外
Writer --> Step : writeの中で例外が発生
note over Step, Writer : コミット前に、書き込みの失敗として検知できる
@enduml
```

冒頭の質問への答えは次のとおりです。`write` の中で例外が発生すれば、Spring Batch はコミット前に書き込みの失敗と分かり、そのチャンクのトランザクションをロールバックできます。一方、コミット時に初めて失敗すると、ライターは既にリターン済みで、書き込みの失敗として扱えません。

## 原因

- **ライターがフラッシュを行っていなかった**: `RepositoryItemWriter` は保存メソッドを呼ぶだけで、フラッシュはコミット時に任せていました。Spring Batch のドキュメントではライター内でのフラッシュが推奨されており、`JpaItemWriter` は[そのように実装されています](https://github.com/spring-projects/spring-batch/blob/4fd95415a2392be12e095e00da3aae606a6709fe/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/database/JpaItemWriter.java#L107)。
- **チャンク全体を受け取るメソッドを指定できなかった**: `setMethodName` で指定したメソッドは、アイテムごとに1回ずつ呼ばれる前提でした。そのため、`saveAllAndFlush(Iterable)` のようなメソッドは想定されていませんでした。

## 対応方針

`RepositoryItemWriter` は `CrudRepository` ベースのまま維持し、フラッシュの手段を2つ追加しています（[コミット b1dad51](https://github.com/spring-projects/spring-batch/commit/b1dad5184d2357889c2b226544c06db3d753acbc)）。当初は `saveAllAndFlush` を持つインターフェースへの変更も提案されましたが、最終的に `JpaRepository` には限定されませんでした。

### 2つの手段の使い分け

| | `setMethodName` で指定 | `flush()` をオーバーライド |
|---|---|---|
| 使う場面 | 保存とフラッシュを1回で行うメソッドがある | 保存とフラッシュが別々の操作になっている |
| 代表例 | `JpaRepository#saveAllAndFlush(Iterable)` | `JpaRepository#flush()` を保存後に呼ぶ |
| サブクラス化 | 不要 | 必要 |

`JpaRepository` を使っているなら、サブクラスが不要な前者が手軽です。

```java
RepositoryItemWriter<Foo> writer = new RepositoryItemWriter<>(jpaRepository);
writer.setMethodName("saveAllAndFlush");
```

Spring の Bean として管理しない場合は、続けて `writer.afterPropertiesSet()` を呼びます。

`RepositoryItemWriterBuilder` でライターを作っている場合については、今回の diff にビルダーの変更は含まれず、動作は別途確認が必要です。

後者は、次のようにサブクラスを作成します。

```java
public class FlushingRepositoryItemWriter<T> extends RepositoryItemWriter<T> {

	public FlushingRepositoryItemWriter(JpaRepository<T, ?> repository) {
		super(repository);
	}

	@Override
	protected void flush() {
		((JpaRepository<T, ?>) this.repository).flush();
	}

}
```

### diff から読み取れる変更内容

中心となる変更は `RepositoryItemWriter.java` にあります。

- **引数の型による呼び分け**: `afterPropertiesSet()` で、指定されたメソッドが `Iterable` を受け取るかどうかを判定し、呼び出し方を切り替えます。`afterPropertiesSet()` は Spring がプロパティ設定後に呼ぶ初期化用のメソッドです。
- **`flush()` フックの追加**: 空でないチャンクを書き込んだ後に、必ず呼ばれる protected メソッドです。デフォルトでは何もしません。
- **`repository` フィールドの公開範囲の変更**: サブクラスから使えるように、`private` から `protected` になりました。

変更後の呼び出し方は次のとおりです。

| `methodName` の指定 | 呼び出し方 |
|---|---|
| 指定なし | `saveAll` にチャンク全体を渡して1回（従来どおり） |
| 単一アイテムを受け取るメソッド | アイテムごとに1回ずつ（従来どおり） |
| `Iterable` を受け取るメソッド | チャンク全体を渡して1回（今回追加） |

ドキュメントでは、`item-reader-writer-implementations.adoc` に使い方とサブクラスの例が、`whatsnew.adoc` に 6.1 の新機能としての紹介が追加されました。

### アップグレード時の注意

- **6.1 に上げるだけではフラッシュされません。** 上記の手段のどちらかを明示的に使う必要があります。
- ライターを `new` で生成し、Spring の Bean として管理しない場合は、`setMethodName` の後に `afterPropertiesSet()` を呼んでください。呼ばないと `Iterable` の判定が行われず、アイテムごとの呼び出しとして扱われます。`saveAllAndFlush` は `Iterable` を受け取るメソッドなので、アイテムを1件ずつ渡す呼び出しでは正しく動きません。`whatsnew.adoc` の例にもこの呼び出しは書かれていません。
- `RepositoryItemWriter` を継承した自作クラスに、`flush()` メソッドや `repository` フィールドが既にある場合は、今回の追加分と衝突しないか確認してください。
- この変更で [#1826](https://github.com/spring-projects/spring-batch/issues/1826) 自体が解決したかどうかは、issue と diff からは判断できません。関連する経緯は [#3950](https://github.com/spring-projects/spring-batch/issues/3950) と [PR 591 のコメント](https://github.com/spring-projects/spring-batch/pull/591#issuecomment-805046582)にあります。

### issue 本文と diff の齟齬

最終コメントで説明された解決内容（`Iterable` を受け取るメソッドへの対応、`flush()` フック、`repository` の protected 化）は diff と一致しており、大きな齟齬はありません。補足は次の1点です。

- 追加されたテストは `saveAll` を指定した場合のものだけで、`saveAllAndFlush` や `flush()` のオーバーライドを直接確認するテストは diff に含まれていません。
