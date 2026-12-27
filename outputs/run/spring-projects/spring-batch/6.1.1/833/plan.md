## 1. 要件の要約
[#833](https://github.com/spring-projects/spring-batch/issues/833)（`AsyncItemProcessor` 使用時の処理エラーの扱い方をドキュメント化する）と、対応する [PR #5607](https://github.com/spring-projects/spring-batch/pull/5607) の差分を、中堅エンジニア向けに日本語で要約します。構成は「課題概要／原因／対応方針」です。

## 2. 前提と未確認点
**前提**
- 入力は `translated.md` と `input_diff.txt` です。
- ラベルは `in: documentation` と `type: enhancement` で、内容も文書の追加要望です。バグではないため、「バグの発生タイミング」は書きません。
- 出力ディレクトリ等の指定はガイドラインに従わず、実行契約を優先します。

**未確認点（要約で断定しないこと）**
- 実行契約にある出力ファイル名と、AI明示・#参照リンク化の具体的な扱いは、計画担当への指示に含まれていません。writer 側に指定があればそれに従い、なければガイドラインの書式を使う想定でよいでしょうか。
- AI明示の `model_name` には、writer が実際に使うモデル名を入れる必要があります。`translated.md` 冒頭の表記は翻訳時のものです。
- issue が参照する [PR 366 のコメント](https://github.com/spring-projects/spring-batch/pull/366#issuecomment-436929835) の例は、入力にありません。差分の方法がその例と同じかは確認できません。
- 差分の XML 例のクラス名は `org.springframework.batch.core.step.item.AsyncItemProcessor`（Writer も同様）です。ページは `spring-batch-integration` 配下にあるため、このパッケージ名が正しいかは入力だけでは確認できません。要約では完全修飾名を断定しないでください。
- PR #5607 のマージ状況、コミット、実際にリリースされたバージョンは、入力にありません。分かるのは、issue のマイルストーンが 6.1.1、状態が closed であることだけです。
- 「影響を受けるバージョン」は 4.1.0 です。一方、差分のサンプルは現行のドキュメント向けなので、4.1.0 でそのまま使えるとは書かないでください。
- セッター方式（`setDelegate`）が廃止・非推奨かどうかは、差分からは分かりません。
- スキップ、リトライ、ロールバックとの関係は入力にないため、触れません。

## 3. 影響範囲
- **参照する入力**：`translated.md`、`input_diff.txt`
- **差分の変更対象**：`spring-batch-docs/modules/ROOT/pages/spring-batch-integration/asynchronous-processing.adoc` の1ファイルのみ
- **呼び出し元・テスト**：差分に本体の Java コードやテストの変更はありません。実行時の挙動は変わらず、文書だけの変更です。
- **説明に登場する型**：`AsyncItemProcessor`、`AsyncItemWriter`、`ItemProcessor`、`ItemWriter`、`ItemProcessListener`、`ItemWriteListener`、`Future`、`Chunk`
- **成果物**：要約 Markdown 1件（計画担当はファイルを作りません）

## 4. 実装手順（writer が要約を書く手順）
1. **冒頭**
   - ガイドラインの書式でAI明示を入れます（日付は 2026年12月27日。生成日が変われば実際の日付）。
   - issue と PR へのリンクを示します。

2. **課題概要**
   - `AsyncItemProcessor` を使うと、委譲先 `ItemProcessor` の例外に対して `ItemProcessListener.onProcessError` が呼ばれないことを説明します。
   - その対処方法がリファレンスに説明されていなかったことを課題とします。
   - `AsyncItemProcessor` と `AsyncItemWriter` の組、および `Future` に、1〜2文の補足を付けます。
   - 業務への影響として、`onProcessError` にエラー記録などを任せている場合、非同期化すると処理側の例外を拾えないことを伝えます。

3. **原因**
   - 仕組み上の理由：委譲先の例外は `Future` に格納され、書き込み時に `AsyncItemWriter` が取り出して元の例外を再スローします。
   - 文書上の理由：javadoc には呼ばれない旨の記載がある一方、代わりの対処方法が示されていませんでした。
   - この2つを分けて書きます。

4. **図（PlantUML のシーケンス図を1つ、Markdown に埋め込む）**
   - 流れは、Step → `AsyncItemProcessor` → 委譲先が例外 → `Future` に格納 → `AsyncItemWriter` が取り出して再スロー → `ItemWriteListener.onWriteError` とします。
   - `onProcessError` が呼ばれないことを注記します。
   - 入力にない内部メソッドや、スレッドの細かな動きは描きません。
   - 状態遷移図は不要です。

5. **表（リスナーの比較を1つ）**
   - `ItemProcessListener.onProcessError`：委譲先 Processor の例外では呼ばれません。
   - `ItemWriteListener.onWriteError`：処理の例外と、委譲先 `ItemWriter` の例外の両方を受け取ります。
   - `onWriteError` に渡るチャンクの中身は、元の入力アイテムではなく `Future` であることを示します。

6. **対応方針**
   - 中心となる内容は次の3点です。
     - ステップに `ItemWriteListener` を登録し、`onWriteError` でエラーを扱います。
     - 失敗した入力アイテムが必要な場合は、委譲先 Processor が投げるカスタム例外にそのアイテムを含めます。
     - このリスナーは書き込みの例外も受け取るため、`onWriteError` に来ても処理エラーとは限りません。
   - 付随する修正は短くまとめます。
     - サンプルをコンストラクタ引数で委譲先を渡す形に変更（Java と XML）
     - 型パラメータの追加
     - 「to configuration」の誤記修正
     - Writer の XML 例で、内側の bean にあった重複する `id` を削除
     - 本文の説明を `delegate` プロパティからコンストラクタ引数に変更
   - 利用者への影響として、本体の挙動は変わらないことと、アップグレードや実装時にはサンプルの書き方を参考にできることを書きます。
   - コードを引用する場合は、差分にあるものだけを最小限にします。

7. **issue と diff の齟齬の確認**
   - 中心となる要望（処理エラーのリッスン方法の説明）は差分で対応されており、明確な矛盾はありません。
   - コンストラクタ方式への変更や誤記修正は issue に記載のない追加の変更なので、その旨を明記します。
   - issue は `onProcessError` が呼ばれない問題への対処を求めています。差分はそれを呼ばれるようにするのではなく、`onWriteError` で扱う方法を示している点を明記します。
   - PR 366 の例との一致は確認できないことを、必要に応じて添えます。

8. **体裁**
   - クラス名とメソッド名はバッククォートで囲みます。
   - `#833` などの番号参照はリンクにします。
   - 入力にあるリンク（[BATCH-2773](https://jira.spring.io/browse/BATCH-2773?redirect=false)、[BATCH-2371](https://jira.spring.io/browse/BATCH-2371)、PR 366）を載せる場合は、リンクを維持します。
   - BATCH-2371 の題名にある「`AsycnItemProcessor`」は原文の綴りです。地の文では `AsyncItemProcessor` と書きます。

## 5. 検証方法
文書の要約なのでビルドやテストは実行せず、次を目視で確認します。
- **構成**：AI明示が先頭にあり、「課題概要／原因／対応方針」がそろい、バグの発生タイミングがないこと。
- **事実**：各記述が `translated.md` か `input_diff.txt` で裏付けられること。第2項の未確認点を断定していないこと。
- **用語**：`onProcessError` と `onWriteError`、Processor と Writer を取り違えていないこと。
- **図と表**：PlantUML の開始・終了指定と構文が正しく、本文や表の内容と一致すること。
- **リンクと体裁**：番号参照がリンクになっていて URL が入力と一致し、バッククォートの漏れがないこと。
- **読者への配慮**：基本概念の説明が長すぎず、固有の概念には1〜2文の補足があること。
