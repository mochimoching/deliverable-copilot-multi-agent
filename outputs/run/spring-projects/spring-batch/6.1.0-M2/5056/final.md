*このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月28日 21:58:55に生成されました。*

# MultiResourceItemReaderBuilderでパターンを使用したリソースの場所の指定をサポート

## 課題概要

`MultiResourceItemReaderBuilder` で、読み込むファイルを `/home/logs/*.csv` のようなパターンで直接指定できるようにしてほしい、という機能追加の要望です。対応は [#5071](https://github.com/spring-projects/spring-batch/issues/5071) で行われ、その後に別コミットで改良されています。**改良後の最終的な API は、今回参照した diff とは異なる可能性があります**（詳細は「メソッド名と `file:` の扱いは要確認」を参照）。

**`MultiResourceItemReader` とは**: 複数のリソース（ファイルなど）を順番に読み込むための `ItemReader` です。1ファイル分の実際の読み込みは、delegate に指定した `FlatFileItemReader` などに任せます。

これまでビルダーが受け取れるのは `Resource` の配列だけでした。パターンで指定したい場合は、利用者が `PathMatchingResourcePatternResolver` を呼び出し、配列に変換してから渡す必要がありました。

**`PathMatchingResourcePatternResolver` とは**: パターンに一致するリソースを探し、`Resource` の配列として返す Spring Framework のクラスです。パターンは Ant 形式で、`?` は1文字、`*` はディレクトリ区切りを除く任意の文字列、`**` は複数階層のディレクトリに一致します。

```java
var resourcePatternResolver = new PathMatchingResourcePatternResolver();
Resource[] resources = resourcePatternResolver.getResources("file:/home/logs/*.csv");

return new MultiResourceItemReaderBuilder<User>()
    .delegate(fileReader)
    .resources(resources)
    .name("multiFileReader")
    .build();
```

issue の提案者は、以前の XML ベースの設定ではパターンが自動的に解決されていたことを挙げ、ビルダー API にも同様の機能があるのが自然だと述べています。

日次で出力される複数の CSV をまとめて取り込むようなバッチでは、この変換用の定型コードが不要になります。PR [#5071](https://github.com/spring-projects/spring-batch/issues/5071) の diff では `resources(Resource...)` は残っているため、`Resource` の配列を渡す既存コードはそのまま使えます。パターン指定への置き換えは任意です。

## 原因

不具合ではなく、ビルダーの機能不足によるものです。`MultiResourceItemReaderBuilder` には解決済みの `Resource` を受け取る `resources(Resource...)` しかなく、パターン文字列を受け取って解決する手段がありませんでした。

## 対応方針

PR [#5071](https://github.com/spring-projects/spring-batch/issues/5071) で `filesPattern(String)` が追加されました。ただし、メンテナーは `.resources("file:/home/logs/*.csv")` の形を望み、別コミットで改良しています。以下は PR 時点の内容なので、使用バージョンの Javadoc で確認してから使ってください。

### PR [#5071](https://github.com/spring-projects/spring-batch/issues/5071) での変更内容

[#5071](https://github.com/spring-projects/spring-batch/issues/5071) の diff では、`MultiResourceItemReaderBuilder` に `filesPattern(String)` メソッドを追加し、`build()` の中でパターンを `Resource` の配列に解決するようにしています。PR 時点では、次のように書けます。

```java
return new MultiResourceItemReaderBuilder<User>()
    .delegate(fileReader)
    .filesPattern("/home/logs/*.csv")
    .name("multiFileReader")
    .build();
```

| 観点 | 変更前 | PR [#5071](https://github.com/spring-projects/spring-batch/issues/5071) 時点 |
|---|---|---|
| 指定方法 | `resources(Resource...)` のみ | `resources(Resource...)` または `filesPattern(String)` |
| パターンの解決 | 利用者が自分で実装 | `build()` が内部で実行 |
| 必須チェック | `resources` が必須 | どちらか一方が必須 |
| 未指定時のメッセージ | `resources array is required.` | `resources array or filesPattern is required.` |

利用時に関係する挙動は次のとおりです。

- **`file:` は自動で付く**: パターンの先頭に必ず `file:` が付加されます。そのためファイルシステム上のファイルが対象で、`file:` や `classpath:` を付けて渡す使い方は想定されていないと考えられます。
- **`resources` が優先される**: 両方を指定した場合は `resources` が使われ、`filesPattern` は例外なく無視されます。
- **一致するファイルが0件の場合**: `strict` の既定値は `false` なので、0件でもエラーにならず、読み込み0件で処理が進みます。ファイルがないことをエラーにしたい場合は `.strict(true)` を指定します（`strict` の動作は既存機能の補足で、issue に記載はありません）。
- **例外の変換**: 解決中に `IOException` が発生すると、`IllegalArgumentException` に包んでスローされます。
- **解決のタイミングは `build()` の実行時**: `build()` の後に作成されたファイルは対象に含まれません。前のステップで生成したファイルを読む構成では、reader がシングルトンの Bean だと、アプリケーションの起動時にパターンが解決され、前のステップで作ったファイルが読み込まれないことがあります。
  - 対策として、たとえば `@StepScope` を付けると、Bean の生成をステップの実行時まで遅らせることができます。
  - この点は一般的な補足で、issue や diff に記載はありません。

### メソッド名と `file:` の扱いは要確認

パターンを指定するメソッドの名前と `file:` の扱いが、issue、コメント、diff で食い違っています。

| 情報源 | メソッド | `file:` の扱い |
|---|---|---|
| issue の本文 | `resourcesPattern(String)` | 記載なし |
| issue のコード例 | `filesPattern(...)` | 付けない |
| メンテナーの案（コメント1） | `resources` のオーバーロード（文字列を渡す） | 利用者が付ける |
| PR [#5071](https://github.com/spring-projects/spring-batch/issues/5071) の diff | `filesPattern(String)` | 自動で付く |
| 改良コミット | 未確認 | 未確認 |

メンテナーは、新しいメソッドの導入よりも `resources` のオーバーロードがよいとコメントし、`.resources("file:/home/logs/*.csv")` という例を示しています。さらに、[#5071](https://github.com/spring-projects/spring-batch/issues/5071) で解決した後、コミット `8ce6762a1c6dea6e30c5a78357ebc74112c29d31` で改良したと述べています。

このコミットの差分は入力に含まれていません。経緯から、メンテナーの案に沿って API が変更された可能性がありますが、これは推測です。6.1.0-M2 以降で利用する際は、`filesPattern` と文字列を受け取る `resources` のどちらが提供されているか、また `file:` を付ける必要があるかを、使用バージョンの Javadoc で確認してください。
