## 課題概要

対象は [#5585](https://github.com/spring-projects/spring-batch/issues/5585)「リスナーの例外がスキャンモードではスキップ可能だが、それ以外では致命的になる」です（発端は [discussion #5578](https://github.com/spring-projects/spring-batch/discussions/5578)）。

要点は、**同じリスナーの不具合でも、通常のチャンク書き込みではステップが失敗するのに、スキャン中はアイテムがスキップされて処理が続いてしまう**ことです。

用語の補足:
- **フォールトトレラントなステップ**: 失敗に対してスキップやリトライを行えるように設定したチャンク指向ステップです。
- **スキップ／リトライ**: ポリシーの条件に応じて、失敗したアイテムを飛ばす、または処理をやり直す仕組みです。
- **スキャン**: チャンクの書き込みが失敗したとき、原因のアイテムを特定するために1件ずつ書き込み直す処理です。

リスナーは例外をスローする設計ではありません。それでも、スキャン中に `ItemWriteListener` の例外が起きると、そのアイテムの書き込み失敗として扱われていました。

件数の不整合も起きます。`afterWrite` が失敗したアイテムは、**書き込み済みとスキップの両方**にカウントされます。

### 修正前後の挙動

スキップポリシーがその例外のスキップを許可する場合の比較です。

| 状況 | 修正前 | 修正後 |
|---|---|---|
| 通常の書き込みで `beforeWrite`／`afterWrite` が例外 | ステップ失敗 | ステップ失敗（変わらず） |
| スキャン中に `beforeWrite`／`afterWrite` が例外 | アイテムをスキップして続行 | **ステップ失敗** |
| 通常の書き込み失敗（`ItemWriter` の例外） | スキャンでスキップ可能 | スキャンでスキップ可能（変わらず） |

```plantuml
@startuml
participant "ChunkOrientedStep" as Step
participant "ItemWriteListener" as Listener
participant "ItemWriter" as Writer

Step -> Writer : write(チャンク)
Writer --> Step : 例外（書き込み失敗）
note over Step : スキャン開始
loop アイテムを1件ずつ
  Step -> Listener : beforeWrite(1件)
  Step -> Writer : write(1件)
  Step -> Listener : afterWrite(1件)
  opt beforeWrite または afterWrite が例外
    Listener --> Step : リスナー例外
    alt 修正前
      note over Step : スキップポリシーで判定し、\n許可されればスキップして続行
    else 修正後
      note over Step : ChunkListener.onChunkError に通知して再送出\n→ ステップ失敗
    end
  end
end
@enduml
```

※図は例外が発生した箇所の扱いを示すものです。`beforeWrite` で例外が起きた場合、そのアイテムの `write` と `afterWrite` は呼ばれません。

## 原因

`ChunkOrientedStep` の `scan` メソッドで、`beforeWrite`、`write`、`afterWrite` の呼び出しが同じ `try` ブロックに入っていました。

そのため、リスナーの例外もアイテムの書き込み失敗と区別されず、スキップポリシーの判定対象になっていました。

`afterWrite` の場合は、書き込み件数を加算した**後**に例外が起きます。そこでスキップ扱いになるとスキップ件数も加算されるため、二重カウントになります。

## 対応方針

### コードの変更

`scan` メソッドで、`beforeWrite` と `afterWrite` の呼び出しを、スキップ判定を行う `try` ブロックの外に分離しました。

- リスナーの例外はスキップポリシーに渡されず、`ChunkListener` の `onChunkError` に通知した上で再送出され、ステップが失敗します。
- スキャン中にこの例外が起きると、`onChunkError` は、最初のチャンク書き込み失敗時の通知とは別にもう一度呼ばれます。
- アイテムをスキップした場合はその場で戻るため、`afterWrite` は呼ばれません。
- `ItemWriter` の書き込み失敗は、引き続きスキップポリシーで判定されます。

追加されたテストには、次の内容を検証するものがあります（この要約の作成にあたって、テストは実行していません）。

- スキャン中の `beforeWrite`／`afterWrite` の例外でステップが `FAILED` になり、書き込みスキップ件数が0であること
- そのとき `ChunkListener` に通知されること
- 通常の書き込み失敗は、これまでどおりスキップできること

issue では、失敗したステップは再起動可能なままであることが期待されています。ただし、追加テストに再起動の検証はありません。

### ドキュメントの変更

- `ItemReadListener`、`ItemProcessListener`、`ItemWriteListener` の Javadoc に、例外をスローする設計ではないことを追記しました。
- リファレンスの `intercepting-execution.adoc` に、ステップのリスナー全般に関する NOTE を追加しました。
- いずれも、リスナーの例外はスキップやリトライの対象にならず、ステップを終了させるという内容です。

issue と diff の間に、明確な齟齬は見当たりません。なお、issue は「どこでも致命的」にすることを求めていますが、今回の diff で処理コードが変わったのは `scan` の書き込みリスナー部分だけです。issue では、スキャンが唯一の残りだと説明されています。

背景として、`StepListenerFailedException` は、ステップリスナーが例外をスローする設計ではないことから、6.0 以降、削除予定の非推奨になっています（今回の変更とは別です）。

### アップグレード時の確認点

- 自分の `ItemWriteListener` が例外をスローする可能性がないかを確認してください。
- 必要なエラー処理は、リスナーの実装内で行ってください。
- スキャン中のリスナー例外がスキップされることで完了していたジョブは、修正後は失敗する可能性があります。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: 入力情報からは特定できません。issue には「v5.x は一貫しておらず、v6 で修正されたが、スキャンだけが残った」とあります。`for: backport-to-6.0.x` ラベルから、6.0.x も影響を受けると推測されます。
- **バグが発生したコミット**: 入力情報からは特定できません。
- **参考（修正側の情報）**: マイルストーンは 6.1.0-RC1 で、修正コミットは [9a2ad579e74f](https://github.com/spring-projects/spring-batch/commit/9a2ad579e74f9782caecb838525a88b6032d7198) です。6.0.x へのバックポートが実施されたか、どのパッチバージョンに反映されるかは不明です。
