*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月27日 23:16:41に生成されました）*

# Jacksonの実行コンテキストシリアライザーが、自身でシリアライズした配列のデシリアライズに失敗する

**Issue番号**: #5636
**状態**: closed | **作成者**: shinseongsu | **作成日**: 2026-11-02
**ラベル**: type: bug, in: core, for: backport-to-6.0.x
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5636

## 内容

**バグの説明**

`JacksonExecutionContextStringSerializer`と`Jackson2ExecutionContextStringSerializer`は、実行コンテキスト内の配列をエラーなくシリアライズしますが、そのデシリアライズには失敗します。コンテキストが読み戻されるのは再起動時(またはステップ実行が再読み込みされるとき)だけなので、問題は遅れて表面化します。つまり、ジョブは正常に実行され、再起動が失敗します。

`JacksonExecutionContextStringSerializer`の場合:

```
tools.jackson.databind.exc.InvalidTypeIdException: Could not resolve type id '[Ljava.lang.String;' as a subtype of `java.lang.Object`: Configured `PolymorphicTypeValidator` (of type `tools.jackson.databind.jsontype.BasicPolymorphicTypeValidator`) denied resolution
```

`Jackson2ExecutionContextStringSerializer`の場合:

```
com.fasterxml.jackson.databind.JsonMappingException: The class with [Ljava.lang.String; and name of [Ljava.lang.String; is not trusted. ...
```

プリミティブ配列でも同じことが起こります(`int[]`の型IDは`[I`です)。

`JacksonExecutionContextStringSerializer`のバリデーターは、パッケージのプレフィックス(`java.lang.`、`java.util.`、...)によってサブタイプを許可します。しかし、配列の型IDは`[`で始まるため、`String`が許可されていても`String[]`は拒否されます。`Jackson2ExecutionContextStringSerializer`はクラス名を固定のセットと照合しますが、このセットにも配列型は含まれていません。

**環境**

Spring Batch `main` (6.1.0-SNAPSHOT)、Java 25。

**再現手順**

```java
@Test
void arrayRoundTrip() throws IOException {
	JacksonExecutionContextStringSerializer serializer = new JacksonExecutionContextStringSerializer();
	Map<String, Object> context = Map.of("names", new String[] { "a", "b" });

	ByteArrayOutputStream out = new ByteArrayOutputStream();
	serializer.serialize(context, out); // works

	serializer.deserialize(new ByteArrayInputStream(out.toByteArray())); // throws InvalidTypeIdException
}
```

**期待される動作**

シリアライザーが書き込んだデータは、再び読み取れるべきです。コンポーネント型がすでに信頼されている配列(例えば`String[]`、`Long[]`、プリミティブ配列)は、デシリアライズされるべきです。

**考えられる修正**

信頼されるセットが現在より広がらないように、`allowIfSubTypeIsArray()`ですべての配列を許可するのではなく、コンポーネント型が既存のルールを満たす場合に配列型を許可します。

- `JacksonExecutionContextStringSerializer`: プリミティブ配列と、許可されたパッケージの配列を受け入れるルールを`PolymorphicTypeValidator`に追加します。
- `Jackson2ExecutionContextStringSerializer`: `TrustedTypeIdResolver`で、コンポーネント型が信頼されている場合に配列型を受け入れます。

これについてPRを提出できます。


## コメント

### コメント 1 by shinseongsu (2026-11-02)

PR: [#5637](https://github.com/spring-projects/spring-batch/issues/5637)
