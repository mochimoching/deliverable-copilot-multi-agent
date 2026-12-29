## 課題概要

`JsonFileItemWriter` で追記モード（`setAppendAllowed(true)`）とカスタムのヘッダー/フッターコールバックを併用し、同じファイルに対して open → write → close を繰り返すと、出力ファイルが無効なJSONになるバグです（[#5432](https://github.com/spring-projects/spring-batch/issues/5432)）。報告者は、[#5272](https://github.com/spring-projects/spring-batch/issues/5272) とほぼ同じ問題が、カスタムコールバックを使う場合に起きるものと説明しています。

**前提となる用語**

- **`appendAllowed`**: 既存の出力ファイルを作り直さず、続きから追記することを許可する設定です。
- **ヘッダー/フッターコールバック**: ファイルの先頭と末尾に任意の文字列を書き込む仕組みです。今回の例では、`{"entries":[ ... ]}` のように配列をオブジェクトで包むために使われています。
- **`reopen`**: `JsonFileItemWriter` の内部メソッドです。既存ファイルの末尾（`]` 以降）を切り詰め、配列の続きを書ける状態に戻します。

**再現時の設定**

```java
writer.setAppendAllowed(true);
writer.setHeaderCallback(hw -> hw.write("{\"entries\":["));
writer.setFooterCallback(fw -> fw.write("]}"));
```

この設定で3回実行すると、次のように壊れます。途中経過は、issueの再現手順とコードから読み取った動きです。

| 実行 | 操作 | 修正前の動き |
|---|---|---|
| 1回目 | 書き込みなしで open → close | 空の配列を持つファイルができる |
| 2回目 | `foo` を書く | 再オープン時に `[` が失われ、その状態で追記される |
| 3回目 | `bar` を書く | `[` が欠けたまま、さらに追記される |

```plantuml
@startuml
title 修正前の動き
participant "利用側" as App
participant "JsonFileItemWriter" as Writer
participant "出力ファイル" as File

== 1回目（書き込みなし） ==
App -> Writer : open() / close()
Writer -> File : ヘッダーとフッターを出力
note right of File : 空の配列

== 2回目（foo） ==
App -> Writer : open()
Writer -> File : reopen() で末尾を切り詰め
note right of File : "[" まで削除される
App -> Writer : write("foo") / close()
Writer -> File : foo とフッターを出力

== 3回目（bar） ==
App -> Writer : open()
Writer -> File : reopen() で "]" 以降を切り詰め
App -> Writer : write("bar") / close()
Writer -> File : bar とフッターを出力
note right of File : 無効なJSON
@enduml
```

**実際の出力（無効なJSON）**

```json
{"entries": "foo",
 "bar"]}
```

**期待される出力の例（空白や改行は実際と異なる場合があります）**

```json
{"entries": ["foo",
 "bar"]}
```

**業務への影響**: 複数回のジョブ実行で1つのJSONファイルに追記し、かつ配列をオブジェクトで包んでいる場合は注意が必要です。特に、処理対象が0件の実行で空の配列が出力され、次の実行で追記すると、このバグの条件に当てはまります。ファイルを読み込む後続処理が、JSONの解析に失敗する可能性があります。

## 原因

`JsonFileItemWriter` の `reopen` が、空の配列を再オープンするときに、残すべき `[` まで削除していたことが原因です。

`reopen` はファイルの末尾から先頭に向かって1バイトずつ走査します。`]` を見つけると、その手前にある最初の非空白文字を調べ、切り詰め位置を決めます。

| `]` の手前の文字 | 意味 | 修正前の切り詰め |
|---|---|---|
| `[` 以外 | 既存の要素がある | `setLength(pos + 1)`：その文字を残す |
| `[` | 配列が空 | `setLength(pos)`：**`[` も削除する** |

カスタムヘッダーを使っていると、`[` が削除された後に `{"entries":` だけが残ります。そこへ要素が追記されるため、配列の開始がない壊れたJSONになります。2回目の実行で要素が書かれた後は「既存の要素がある」と判定されるので、失われた `[` は3回目以降も復元されません。

## 対応方針

[#5433](https://github.com/spring-projects/spring-batch/issues/5433)（[PR](https://github.com/spring-projects/spring-batch/pull/5433)）で、`JsonFileItemWriter` の `reopen` における末尾の判定と切り詰め位置が修正されました。diffの範囲では、公開APIの追加や変更はありません。

**変更点**

1. **空の配列でも `[` を残す**: 切り詰め位置を、要素の有無にかかわらず `setLength(pos + 1)` に統一しました。
2. **`[` で終わるファイルに対応**: `]` より先に `[` が見つかり、その後ろが空白だけの場合は、既存の要素がない配列と判断します。`hasExistingItems` を `false` にし、`[` の直後で切り詰めます。
3. **フッター内の `[` の誤認を防止**: 変更点2の判定用に、変数 `trailingWhitespaceOnly` を追加しました。末尾から走査して空白以外の文字に出会うと `false` になるため、フッターの文字列に含まれる `[` を配列の開始とみなしません。

**ファイル末尾の状態ごとの比較**

| 末尾の状態 | 修正前 | 修正後 |
|---|---|---|
| 空の配列（例: `{"entries":[]}`） | `[` も削除 | `[` を残す |
| 要素がある配列 | 最後の要素の直後で切り詰め | 変更なし |
| `[` で終わる（例: `{"entries":[`） | 末尾の `[` を配列の開始として扱う判定がない | `[` の直後から追記できる |
| フッターの文字列に `[` を含む（例: `],"status":"[pending"}`） | 末尾の `[` に対する判定自体がない | 新しい判定で誤認しないよう考慮 |

**追加されたテスト**

- `appendAllowedWithCustomHeaderAndFooter`: issueと同じ手順で、各実行後のJSONが有効であること
- `appendAllowedWithExistingContentContainingArrayBeforeCustomArray`: 手前に別の配列（`"existing": [1, 2]`）があり `[` で終わるファイルでも、既存の内容を壊さず追記できること
- `appendAllowedWithCustomFooterContainingArrayStartInString`: フッターの文字列に `[` が含まれていても、正しく追記できること

**issue本文とdiffの照合**

- **一致する点**: `reopen` が文字を削除しているという報告者の見立てと、`[` が削除されるというコメントの分析は、diffの内容と合っています。
- **齟齬がある点**: コメントでは「既存のルート配列の動作は変更しない」という方針が示されています。一方、diffの `setLength(pos + 1)` はカスタムヘッダーの有無で分岐しないため、空のルート配列（`[]`）でも切り詰め位置が変わります。最終的な出力に違いが出るかどうかは、diffだけでは判断できません。
- **diffだけにある点**: `[` で終わるファイルと、フッターの文字列に `[` を含むケースは、issueの再現手順にはなく、PRで追加で考慮されたものです。

## バグの発生タイミング

- **バグの発生したSpring Batchのバージョン**: 5.2.6（報告者の環境）。6.0.4でも同じはずだと報告者は推測しています。
- **バグが発生したコミット**: 入力情報からは特定できません。issueでは、問題の箇所として[コミット `91a81b6` 時点の `JsonFileItemWriter#reopen`](https://github.com/spring-projects/spring-batch/blob/91a81b6870657210b6eeb7c072958c0a134ed21c/spring-batch-infrastructure/src/main/java/org/springframework/batch/infrastructure/item/json/JsonFileItemWriter.java#L137)が示されていますが、これは該当コードの参照先であり、バグが混入したコミットとは書かれていません。

修正のマイルストーンは6.1.0-M2で、`for: backport-to-6.0.x` ラベルも付いています。6.0.xのどのバージョンに含まれるか、5.2.xにも適用されるかは入力情報からは分からないため、アップグレード時は適用先のリリースノートを確認してください。
