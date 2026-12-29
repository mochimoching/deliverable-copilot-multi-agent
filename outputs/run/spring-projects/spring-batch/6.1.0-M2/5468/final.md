*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 14:43:29に生成されました。*

# チャンク指向ステップで@OnChunkErrorが一度も呼び出されない

## 課題概要

チャンク指向ステップで、`@OnChunkError` を付けたメソッドが一度も呼び出されないというバグです。リスナーの登録は成功し、例外も警告ログも出ないため、呼ばれていないことに気付きにくいのが特徴です。

### 用語の補足

- **`@OnChunkError`**: チャンクの処理でエラーが起きたときに呼び出すメソッドを示す、6.0 で追加されたアノテーションです。メソッドのシグネチャは `void onChunkError(Exception, Chunk)` です。
- **リスナープロキシ**: アノテーション付きのクラスを、`ChunkListener` などのリスナーインターフェースとして呼び出せるようにする代理オブジェクトです。`listener(Object)` でリスナーを登録すると、内部で作られます。
- **`StepListenerMetaData`**: 「どのアノテーションを、どのインターフェースのどのメソッドに対応させるか」を定義した enum です。プロキシはこの定義をもとに作られます。

### 再現結果

報告者は、2番目のチャンクでライターが例外をスローするステップに、リスナーを `listener(Object)` で登録して確認しています。

| リスナーの書き方 | `beforeChunk` / `afterChunk` | エラー時の `onChunkError` |
|---|---|---|
| `ChunkListener` インターフェースを実装 | 呼ばれる | 呼ばれる |
| アノテーション（`@BeforeChunk` / `@AfterChunk` / `@OnChunkError`） | 呼ばれる | **呼ばれない**（本来は呼ばれるべき） |

### 業務への影響

影響を受けるのは、`ChunkOrientedStepBuilder` で組み立てたステップに、`@OnChunkError` を付けたクラスを `listener(Object)` で登録している場合です。ソース内で `@OnChunkError` を検索すれば、該当箇所を洗い出せます。

`@OnChunkError` で実装したエラー通知、クリーンアップ、失敗カウンターなどが、実行されないまま見過ごされます。ステップの失敗自体は通常どおり報告されるので、リスナー側の問題を示す手がかりもありません。

### 回避策

アノテーションの代わりに `ChunkListener` を実装し、`onChunkError(Exception, Chunk)` をオーバーライドします。

```java
public class MyChunkListener implements ChunkListener<Integer, Integer> {

	@Override
	public void onChunkError(Exception exception, Chunk<Integer> chunk) {
		// エラー通知など
	}
}
```

※ 上のコードは回避策を示すための例で、issue に記載されたものではありません。型引数は実際のステップに合わせてください。

## 原因

`StepListenerMetaData` に、`@OnChunkError` に対応する定数がなかったことが原因です。次の流れで、呼び出しが黙ってスキップされます。

1. リスナー登録時は、`StepListenerMetaData` の定数を1つずつ調べてアノテーション付きメソッドをプロキシに紐付けるが、`@OnChunkError` の定数がないため、`onChunkError(Exception, Chunk)` には何も紐付かない。
2. チャンク処理のエラー時に、プロキシの `onChunkError(Exception, Chunk)` を呼び出しても、利用者のメソッドは実行されない。

```plantuml
@startuml
participant "ChunkOrientedStepBuilder" as Builder
participant "AbstractListenerFactoryBean" as Factory
participant "StepListenerMetaData" as Meta
participant "ChunkOrientedStep" as Step
participant "リスナープロキシ" as Proxy
participant "利用者のリスナー\n(@OnChunkError)" as Listener

== リスナー登録時 ==
Builder -> Builder : @OnChunkError を検出
Builder -> Factory : プロキシの構築
Factory -> Meta : 定数を順に調べる
note right of Meta
  修正前: OnChunkError の定数なし
  修正後: ON_CHUNK_ERROR あり
end note
Factory --> Builder : プロキシ

== チャンク処理のエラー時 ==
Step -> Proxy : onChunkError(Exception, Chunk)
alt 修正前
  Proxy --> Step : 何も実行しない（例外も警告もなし）
else 修正後
  Proxy -> Listener : @OnChunkError のメソッドを呼び出す
end
@enduml
```

名前の似た `AFTER_CHUNK_ERROR` は、非推奨の `ChunkListener#afterChunkError(ChunkContext)` 用です。このメソッドを呼び出すのは `TaskletStep` だけで、`ChunkOrientedStep` からは呼ばれないため、代わりにはなりません。

`ChunkOrientedStep` は 6.0 で追加されたチャンク処理の新しい実装で、`ChunkOrientedStepBuilder` で組み立てます。従来の `SimpleStepBuilder` で組み立てたチャンク処理は、`TaskletStep` として動きます。

報告者は、[#4961](https://github.com/spring-projects/spring-batch/issues/4961) で `@BeforeChunk` / `@AfterChunk` を `Chunk` のシグネチャに移行した変更と、6.0 で `@OnChunkError` を追加した変更の両方から、この定義が漏れたと推測しています。

## 対応方針

### 修正内容

[#5469](https://github.com/spring-projects/spring-batch/issues/5469) の diff では、`StepListenerMetaData` に定数 `ON_CHUNK_ERROR` を追加しています。

```java
ON_CHUNK_ERROR("onChunkError", "on-chunk-error-method", OnChunkError.class, ChunkListener.class, Exception.class,
		Chunk.class),
```

これにより、`@OnChunkError` を付けたメソッドが `ChunkListener#onChunkError(Exception, Chunk)` に紐付き、エラー時に呼び出されるようになります。

あわせて `StepListenerFactoryBeanTests` に、プロキシの `onChunkError` を呼び出すと `@OnChunkError` のメソッドが実行されることの検証が追加されています。チャンク指向ステップ全体を動かすテストは、この diff には含まれていません。

### アップグレード時の確認ポイント

- 既存の `@OnChunkError` メソッドは、修正を含むバージョンに上げると実際に動き始めます。通知やクリーンアップが意図どおりの内容か、事前に確認しておくと安心です。
- 回避策として `ChunkListener` の実装を併用している場合は、同じ処理が二重に実行されないか確認してください。
- `@AfterChunkError` だけを持つクラスは、この修正後も `ChunkOrientedStepBuilder#listener(Object)` では登録されません。`@OnChunkError`（修正を含むバージョンの場合）か、`ChunkListener#onChunkError` の実装に置き換えてください。

### 関連する課題

- [#4961](https://github.com/spring-projects/spring-batch/issues/4961) / [#4969](https://github.com/spring-projects/spring-batch/issues/4969): `@BeforeChunk` / `@AfterChunk` が `Chunk` を受け取るようにした修正。`AFTER_CHUNK_ERROR` は移行の対象になりませんでした。
- [#5297](https://github.com/spring-projects/spring-batch/issues/5297): `SimpleStepBuilder` での、`ChunkContext` を引数に取る `@AfterChunkError` の問題。黙って失敗する本件と異なり、`IllegalArgumentException` がスローされます。
- [#5226](https://github.com/spring-projects/spring-batch/issues/5226): 6.x で、`ItemReader` に実装した `ChunkListener` のコールバックが呼び出されない問題。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 6.0.4（報告環境。Spring Boot 4.1.0、Java 17）。`@OnChunkError` は 6.0 で追加されたため、それ以前の 6.0.x にも同じ問題があった可能性がありますが、issue と PR の diff からは確認できません。
- **バグが発生したコミット**: issue に記載がなく、特定できていません。
- **修正の予定**: マイルストーンは 6.1.0-M2 です。`for: backport-to-6.0.x` ラベルも付いていますが、バックポートの実施状況と対象バージョンは issue と PR の diff からは確認できません。
