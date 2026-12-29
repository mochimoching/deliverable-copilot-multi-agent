## 1. 要件の要約

- `translated.md` と `input_diff.txt` をもとに、issue #5429 の修正内容を中堅の Spring Batch 利用者向けに日本語で要約する記事を作る。
- 題材はリファレンス「Registering ItemStream with a Step」の誤った例の修正である。`ItemStream` を実装している `CompositeItemWriter` が「`ItemStream` ではない」例に使われていたため、`ClassifierCompositeItemWriter` に差し替えた。
- 構成は「課題概要／原因／対応方針／バグの発生タイミング」とする。`type: bug` ラベルがあるため、発生タイミングの節も必要になる。

## 2. 前提と未確認点

**前提（入力で確認済み）**
- ドキュメントのみの課題で、diff の変更対象も `.adoc` 1 ファイルだけである。ライブラリの動作は変わらない。
- マイルストーンは 6.1.0-M2 で、`for: backport-to-6.0.x` ラベルが付いている。
- 対応 PR は #5431 である。

**未確認点（記事で断定しない）**
- **発生バージョンと原因コミット**: どちらも入力に記載がない。issue 内のコミット `d8447d8…` は `CompositeItemWriter` の実装を示す参照リンクで、バグの混入コミットではない。
- **誤った記述が残った経緯**: 記載がない。「過去は正しかったが実装変更に追従しなかった」などの推測は書かない。
- **6.0.x へのバックポート**: ラベルはあるが、実施済みか、どのバージョンに入ったかは不明。
- **`ClassifierCompositeItemWriter` の性質**: 「`ItemWriter` のみを実装し、委譲先のライフサイクルを管理しない」という説明の根拠はコメント 1 と修正後の本文で、diff に実装コードはない。
- **Bean 定義の有無**: diff にあるのは参照名の変更だけで、`classifierCompositeItemWriter()` や `classifierCompositeWriter` の定義がページ内にあるかは分からない。
- **関連 issue（#2043、#1419、#2740）の内容**: 番号しか分からない。#1419 について「重複で再オープンできない」と書かれているのみ。
- **PR のマージ状況**: 明示的な記載はない。分かるのは、issue が closed で、fmbenhassine がコメント 3 で方向性に賛同していることまで。

**要確認の質問（回答がなければ括弧内で進める）**
- AI 明示行と `#` 参照のリンク化は「実行契約が優先」とされているが、具体的な扱いが書かれていない。writer が付けるのか、後工程で付けるのか。（writer への指示に従い、指示がなければガイドラインどおり付ける）

## 3. 影響範囲

**記事作成で扱うファイル**
- 主な入力: `translated.md`、`input_diff.txt`
- 訳の確認用: `input_issue.md`
- 出力先: writer への実行契約に従う。この計画では指定しない。

**記事で説明する修正の範囲**
- 対象は `spring-batch-docs/modules/ROOT/pages/step/chunk-oriented-processing/registering-item-streams.adoc` のみ。

| 箇所 | 修正前 | 修正後 |
|---|---|---|
| Java 例の `.writer(...)` | `compositeItemWriter()` | `classifierCompositeItemWriter()` |
| XML 例の `writer` 属性 | `compositeWriter` | `classifierCompositeWriter` |
| 解説文の主語 | `CompositeItemWriter` | `ClassifierCompositeItemWriter` |

- `.stream(fileItemWriter1())`、`.stream(fileItemWriter2())` と XML の `<streams>` は変更されていない。
- 製品コードとテストの変更は diff に含まれない。

## 4. 実装手順

1. **入力を読む**: `translated.md` と `input_diff.txt` を通読し、issue の主張、コメントの提案、実際の変更を分けて整理する。

2. **冒頭を書く**: AI 明示行は実行契約に従う。続けてタイトルを置き、ドキュメントのみの修正であることを早めに伝える。

3. **「課題概要」を書く**
   - 旧ページの例と「`CompositeItemWriter` は `ItemStream` ではない」という説明が、実装と矛盾していたことを示す。
   - `ItemStream` の役割（`open`／`update`／`close` によるリソースの開閉と状態保存）を 1〜2 文で補足する。
   - Step に直接設定した reader や writer は自動で登録されるが、委譲先の間接的なストリームは検出されない場合があることを補足する。
   - 2 つのライターの比較表を入れる。列は「`ItemStream` か」「委譲先へのライフサイクル伝播」「委譲先の `.stream()` 登録の要否」とする。
   - 業務への影響を書く。
     - `CompositeItemWriter` では、委譲先の手動登録は本来不要である。
     - `ClassifierCompositeItemWriter` では、`ItemStream` である委譲先の明示登録が必要である。
     - 今回の修正によるアプリケーションの動作変更はない。
   - 登録漏れや二重登録で起きる具体的な症状は入力にないため、断定しない。

4. **図を入れる**
   - PlantUML のシーケンス図を 1 つ、md に埋め込む。
   - `CompositeItemWriter` 経由で委譲先に伝播する場合と、`ClassifierCompositeItemWriter` で `.stream()` 登録により Step から直接呼ばれる場合を対比する。
   - 状態遷移を伴う課題ではないため、状態遷移図は使わない。

5. **「原因」を書く**
   - 例に選ばれたクラスが、説明したい概念（自動検出されないストリームの明示登録）に合っていなかったことを原因とする。
   - `.stream()` で明示登録するという概念自体は正しい、と issue 報告者も認めていることを添える。

6. **「対応方針」を書く**
   - コメント 1 の提案、PR #5431、コメント 3 の賛同という流れを短くまとめる。
   - diff の 3 か所の変更を、セクション 3 の表をもとに示す。
   - `.stream()` の登録部分を残したまま、writer の差し替えで説明と例を整合させた点を説明する。

7. **issue と diff の齟齬を確認し、結果を書く**
   - 方針については、Java と XML の両方の例を更新するという提案と diff が一致しており、実質的な齟齬はない。
   - 表記の違いとして、issue 本文は `fileWriterItem1()`／`fileWriterItem2()`、diff は `fileItemWriter1()`／`fileItemWriter2()` である。記事では diff の表記を使い、違いを一言注記する。
   - 報告者は適切な代替例を見つけられなかったと書いており、代替案はコメント 1 で出たものである。提案者を取り違えない。
   - 本文の「リスナーを登録」は原文も listener だが、文脈上はストリームの登録を指す。要約では「ストリームの登録」と書く。

8. **「バグの発生タイミング」を書く**
   - 発生バージョンと発生コミットは、どちらも「入力情報からは特定できない」と明記する。
   - 修正先マイルストーン 6.1.0-M2 と 6.0.x 向けバックポートラベルは、発生バージョンと区別して記載する。

9. **体裁を整える**: クラス名とメソッド名をバッククォートで囲み、入力にあるリンクを維持する。`#` 参照の扱いは実行契約に従う。

## 5. 検証方法

writer の完成稿を入力ファイルと突き合わせ、次を確認する。

- **構成**: 必須の 4 節がそろい、冒頭の明示行が実行契約どおりである。
- **正確性**: 2 つのライターの `ItemStream` 実装の有無と登録の要否が、逆になっていない。
- **diff との一致**: 変更 3 か所の修正前後の名称が `input_diff.txt` と一致する。特に、Java の `classifierCompositeItemWriter()` と XML の `classifierCompositeWriter` を混同していない。
- **推測の排除**: 発生バージョン、混入コミット、バックポートの完了、関連 issue の内容を断定していない。`d8447d8…` を原因コミットとして扱っていない。
- **影響の伝わり方**: ドキュメントのみの修正であることと、読者が自分の Step 定義で見直す点が読み取れる。
- **図と表**: PlantUML に `@startuml` と `@enduml` があり、構文エラーなく描画できる。内容が本文と矛盾しない。
- **リンクと表記**: リンク先が入力と一致し、クラス名とメソッド名がバッククォートで囲まれている。
