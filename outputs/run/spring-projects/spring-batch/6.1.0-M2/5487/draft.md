## 課題概要

`ResourcesItemReader` にはビルダーがなく、Java設定で「`/data/inputs/*.csv` に一致するファイル」のようなパターン指定をするには、パターンを解決するコードを利用者が自分で書く必要がありました。このissueは、他のリーダーやライターと同じ書き方ができ、ファイルパターンも指定できるビルダーの追加を求める機能追加の要望です（マイルストーンは6.1.0-M2）。

**`ResourcesItemReader`とは**: ファイルの中身ではなく、`Resource`（ファイルなどを表すSpringの抽象）そのものを1件ずつアイテムとして返すリーダーです。複数ファイルの中身を続けて読む `MultiResourceItemReader` とは役割が異なります。

設定方法ごとの違いは次のとおりです。

| 設定方法 | パターンを解決するのは誰か | 記述量 |
|---|---|---|
| XML設定 | Spring（`ResourceArrayPropertyEditor`） | 特別な設定は不要 |
| 従来のJava設定 | 利用者（`PathMatchingResourcePatternResolver` を自分で呼ぶ） | リゾルバーの生成、解決、セットが必要 |
| 提案されたビルダー | ビルダー | `filesPattern` にパターンを渡すだけ |

- **`ResourceArrayPropertyEditor`**: XMLに書いたパターン文字列を `Resource[]` に変換する仕組みです。XML設定では、これが働くためパターンをそのまま書けました。
- **`PathMatchingResourcePatternResolver`**: `*` や `**` などを使うAnt形式のパターンから、一致する `Resource` の配列を取得するクラスです。

従来のJava設定:

```java
var resourcePatternResolver = new PathMatchingResourcePatternResolver();
ResourcesItemReader reader = new ResourcesItemReader();
reader.setResources(resourcePatternResolver.getResources("file:/data/inputs/*.csv"));
reader.setName("resourcesReader");
```

issueで提案された書き方:

```java
ResourcesItemReader reader = new ResourcesItemReaderBuilder()
    .filesPattern("/data/inputs/*.csv")
    .name("resourcesReader")
    .build();
```

この提案は、`MultiResourceItemReaderBuilder` に同じパターン指定を加える [#5056](https://github.com/spring-projects/spring-batch/issues/5056)（PR [#5071](https://github.com/spring-projects/spring-batch/issues/5071)）と対になるもので、2つのビルダーの命名とセマンティクスをそろえる狙いがあります。

## 原因

不具合ではなく、機能の不足によるものです。

- `ResourcesItemReader` は、`org.springframework.batch.infrastructure.item.file` パッケージで唯一ビルダーを持たないリーダーでした。
- 設定手段は、デフォルトコンストラクタと `setResources(Resource[])` に限られていました。
- Javadocでは「設定にはパターンを使用してください」と勧めているものの、Java設定にはXML設定のような自動変換がなく、パターンの解決は利用者任せでした。

## 対応方針

[#5488](https://github.com/spring-projects/spring-batch/issues/5488) で、ビルダークラス `ResourcesItemReaderBuilder` が新規に追加されました。ただし、**マージ後に別コミットで改良されており、以下で説明するPRのdiffは最終形ではない可能性があります**（後述の「issueとdiffの齟齬」を参照）。

### PR時点のビルダーのメソッド

| メソッド | 役割 |
|---|---|
| `name(String)` | `ExecutionContext` に保存するキーの計算に使う名前を設定する |
| `resources(Resource...)` | アイテムとして返すリソースを直接指定する |
| `filesPattern(String)` | 対象ファイルをAnt形式のパターン（`*`、`**`、`?`）で指定する |
| `build()` | 設定内容から `ResourcesItemReader` を生成する |

**`ExecutionContext`とは**: 再起動などに備えて、処理の進捗を保存する領域です。たとえば名前を `fooReader` にすると、読み取り件数は `fooReader.COUNT` というキーで保存されます。

### `build()`の動作（PR #5488時点）

```plantuml
@startuml
title ResourcesItemReaderBuilder.build() の動作（PR #5488時点）
start
if (resources と filesPattern が両方とも未指定?) then (はい)
  :IllegalArgumentException をスロー;
  stop
else (いいえ)
endif
:ResourcesItemReader を生成;
if (resources が指定されている?) then (はい)
  :resources をセット\n(filesPattern は無視);
else (いいえ)
  :"file:" + filesPattern を解決;
  if (IOException が発生?) then (はい)
    :IllegalArgumentException に包んでスロー;
    stop
  else (いいえ)
    :解決した Resource[] をセット;
  endif
endif
if (name に文字がある?) then (はい)
  :name をセット;
else (いいえ)
endif
:ResourcesItemReader を返す;
stop
@enduml
```

利用時に注意したい点は次のとおりです。

- **両方指定しても例外にならない**: `resources` が優先され、`filesPattern` は無視されます。
- **パターンは `build()` の時点で解決される**: 生成後に配置されたファイルは対象に入りません。前のステップで作られるファイルを読む場合などは、リーダーを生成するタイミングに注意が必要です。
- **`name` は `build()` で必須チェックされない**: 未指定でもビルダー自体は例外をスローしません。

テストでは、リソースの直接指定、パターン指定、名前の反映、リソースとパターンが両方とも未指定の場合の例外が確認されています。

### issueとdiffの齟齬

| 観点 | issue | diff（PR #5488） |
|---|---|---|
| メソッド名 | `filesPattern(String)` を提案 | 提案どおり `filesPattern(String)` |
| プレフィックス | メンテナーは、メソッドをリソースの種類に依存しない形にし、プレフィックスの選択は利用者に委ねたいとコメント | **`file:` を固定で付加しており、方針と異なる** |
| 最終形 | [#5488](https://github.com/spring-projects/spring-batch/issues/5488) で解決後、コミット `930ef884df5362563b1db39353f5f9c7d1057997` で改良したとコメント | **改良分は含まれない** |

コメントの流れから、改良コミットでプレフィックスの扱いやメソッド名が見直された可能性がありますが、これは推測であり、入力の情報だけでは最終的なAPIを確認できません。利用する際は、6.1.0-M2以降のJavadocかソースで、メソッド名と、`file:` などのプレフィックスを自分で付ける必要があるかを確認してください。

### 業務への影響

- **新しく書くJava設定**: リゾルバーを呼び出す定型コードが不要になり、他のリーダーと同じビルダー形式で書けます。
- **既存のコード**: PRのdiffは新規ファイルの追加だけで、`ResourcesItemReader` 本体は変更していません。この範囲では、`setResources` を使う既存コードをアップグレードのために書き換える必要はありません。
