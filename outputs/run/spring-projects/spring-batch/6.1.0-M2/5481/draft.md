## 課題概要

Windows 11 で `spring-batch-samples` のテストを実行すると、改行コードの違い（CRLF と LF）が原因で `JsonFunctionalTests.testJsonReadingAndWriting` が失敗する、という報告です。

失敗するのはサンプルモジュールのテストです。JSON の読み書きなど、Spring Batch 本体の機能に不具合があるという記述は issue にありません。

**影響を受ける人**

| 立場 | 影響 |
|---|---|
| Spring Batch を依存ライブラリとして使い、業務バッチを開発・運用している | 提供された diff はテストクラスのみの変更で、バッチ実行時の動作は変わらない |
| Windows で Spring Batch のリポジトリをクローンし、テストやビルドを実行する | テストが失敗する可能性がある。既存クローンでは後述の作業が必要 |

**発生条件と再現手順**

- OS: Windows 11
- Git の設定: `core.autocrlf = true`（issue によると Windows でのデフォルト）
- 上記の環境でリポジトリをクローンし、次のコマンドを実行する

```
./mvnw test -pl spring-batch-samples -Dtest=JsonFunctionalTests
```

ファイルのハッシュ値が一致せず、次のエラーになります。

```
org.opentest4j.AssertionFailedError: expected: <94aaf821bbf8778e60af809a1759befc> but was: <e60a4e5156405dd012e0682933232dc5>
```

期待される動作は、このテストがどの OS でも一貫して成功することです。

**用語の補足**

- **CRLF と LF**: どちらも改行を表す文字です。Windows では CRLF（`\r\n`）、Linux や macOS では LF（`\n`）が主に使われます。画面上は同じに見えても、ファイルのバイト列は異なります。
- **`core.autocrlf`**: Git の改行コード自動変換の設定です。`true` の場合、チェックアウト時にテキストファイルの LF を CRLF に、コミット時に CRLF を LF に変換します。
- **MD5 ハッシュによる比較**: ファイルのバイト列から計算した値同士を比べる方法です。改行コードが違うだけでも、値は別のものになります。

**失敗までの流れ（修正前）**

```plantuml
@startuml
participant "Git" as Git
participant "期待値ファイル\n(src/main/resources/.../trades.json)" as Expected
participant "JsonFunctionalTests" as Test
participant "サンプルジョブ" as Job
participant "出力ファイル\n(target/test-outputs/trades.json)" as Actual

Git -> Expected : チェックアウト時に CRLF へ変換\n(core.autocrlf = true)
Test -> Job : ジョブを実行
Job -> Actual : JSON を出力（LF）
Test -> Test : assertFileEquals を呼び出し
Test -> Expected : MD5 を計算（CRLF を含む）
Test -> Actual : MD5 を計算（LF）
Test -> Test : ハッシュ値が不一致のためテスト失敗
@enduml
```

※ 出力ファイルが LF である点は、issue の説明と diff の修正内容から読み取ったものです。

## 原因

期待値ファイル `trades.json` が Windows では CRLF でチェックアウトされ、ジョブが出力する LF のファイルとバイト列が異なっていたことが原因です。

加えて、比較に使う `assertFileEquals` メソッドは両ファイルの MD5 ハッシュを比べる実装で、改行コードの差を吸収できませんでした。そのため、JSON の内容が同じでも不一致と判定されていました。

## 対応方針

対応は、テストの比較処理の変更と `.gitattributes` の導入の2つです。

### 1. 比較処理の変更（[#5491](https://github.com/spring-projects/spring-batch/pull/5491)）

`JsonFunctionalTests` の `assertFileEquals` が、次のように変更されました。

| 項目 | 修正前 | 修正後 |
|---|---|---|
| 比較方法 | `DigestUtils.md5DigestAsHex` で求めた MD5 ハッシュを比較 | `Files.readString` で読み込んだ文字列を比較 |
| 期待値ファイル | そのまま使用 | CRLF を LF に置換してから比較 |
| 出力ファイル（実際値） | そのまま使用 | そのまま使用（正規化しない） |

**改行コードを正規化するのは期待値側だけ**です。ジョブの出力が CRLF になった場合は、これまでどおりテストが失敗し、変化を検出できます。

この動作を確認するテストも2つ追加されました。

- `testFileComparisonNormalizesCrLfInExpectedFile`: 期待値ファイルが CRLF でも、一致と判定されることを確認する
- `testFileComparisonDoesNotNormalizeActualFile`: 出力ファイルが CRLF の場合は、比較が失敗することを確認する

### 2. `.gitattributes` の導入

コメントによると、改行コードを LF に強制する共通の gitattributes ファイルも、コミット [d7c905a](https://github.com/spring-projects/spring-batch/commit/d7c905a886088f0cd236775ba1ece5233256379a) で導入されました。`.gitattributes` は、改行コードなどの扱いをリポジトリ側で指定するファイルです。

**Windows の既存クローンでは、`git add --renormalize .` の実行が必要**と案内されています。

### issue 本文・コメントと diff の差異

- **対応手段**: issue 本文が提案しているのは `.gitattributes` の利用ですが、提供された diff に含まれるのは比較処理の変更だけです。`.gitattributes` は別コミットで導入されているため、両者は矛盾ではなく補完関係にあります。具体的な設定内容は、提供された diff からは確認できません。
- **正規化の範囲**: コメントでは「ファイル比較の前に行末を正規化する」とだけ説明されていますが、diff で正規化されるのは期待値側のみです。
- **CRLF になるファイル**: issue 本文は「テストリソースファイル」が CRLF になり、「生成されるファイルのチェックサム」が変わると説明しています。一方、diff を見ると、チェックアウトの影響を受けるのは `src/main/resources/` 配下の期待値ファイルで、ジョブの出力ファイルではありません。

## バグの発生タイミング

- **バグが発生した Spring Batch のバージョン**: issue に記載がなく、特定できません。
- **バグが発生したコミット**: issue にも diff にも記載がなく、特定できないため、リンクは掲載していません。

参考として、関連する情報は次のとおりです。いずれも発生バージョンを示すものではありません。

- 報告日: 2026-08-05
- 修正のマイルストーン: 6.1.0-M2
- ラベル: `for: backport-to-6.0.x`（6.0.x 系へのバックポート対象を示すもの。実施状況は入力情報からは確認できません）
