## 課題概要

`DelimitedLineTokenizer` が、引用符文字（`"`）1文字だけのフィールドを含む行をトークン化すると `StringIndexOutOfBoundsException` をスローする、という課題です（[#5519](https://github.com/spring-projects/spring-batch/issues/5519)）。

**`DelimitedLineTokenizer` とは**: CSV などの区切り文字形式の1行をフィールドに分割するトークナイザーです。`FlatFileItemReader` の `LineTokenizer` として使うのが一般的です（利用形態は一般的な使い方からの補足です）。

再現コード:

```java
new DelimitedLineTokenizer().tokenize("a,\"");
// java.lang.StringIndexOutOfBoundsException: Range [3, 2) out of bounds for length 3
```

| 入力行 | 修正前 | 修正後（期待動作） |
|---|---|---|
| `a,"`（最後のフィールドが `"` 1文字） | `StringIndexOutOfBoundsException` | 2フィールド目が リテラルの `"` |
| `"`（行全体が `"` 1文字） | リテラルの `"` を返す | 同左（変わらず） |

同じ「`"` 1文字」でも、行全体の場合は動作し、複数フィールドのうちの1つの場合だけ失敗するという不整合がありました。

業務への影響（想定）: 引用符1文字だけのフィールドを含むデータを `FlatFileItemReader` 等で読むと、読み込みが例外で失敗する可能性があります。これは入力に明記されたものではなく、上記の使われ方からの推測です。

```plantuml
@startuml
start
:tokenize("a,\"") でトークン "\"" を処理;
:行全体の長さ >= 2 → true;
:先頭文字が引用符 → true;
:末尾文字（同じ文字）が引用符 → true;
:endIndex = len - 2 = -1;
:line.substring(beginIndex, beginIndex - 1);
#pink:StringIndexOutOfBoundsException;
stop
@enduml
```

## 原因

`substringWithTrimmedWhitespaceAndQuotesIfQuotesPresent` が、トークンが引用符で囲まれているかを判定する際の長さガードで、トークンの長さ（`len`）ではなく行全体の長さ（`line.length()`）を見ていたためです。

```java
if ((line.length() >= 2) && isQuoteCharacter(line.charAt(start))
        && isQuoteCharacter(line.charAt(start + len - 1))) {
```

トークンが引用符1文字だけの場合、先頭と末尾の判定が同じ文字に対して成立してしまいます。その結果 `endIndex`（`len - 2`）が `-1` になり、`line.substring(beginIndex, beginIndex + endIndex)` が不正な範囲となって例外が発生します。行全体が `"` だけの場合は行の長さが 1 でガードが false になるため、問題が表面化していませんでした。

## 対応方針

issue 本文では、ガードをトークンの長さ（`len >= 2`）で判定するよう修正する方針が示されており、PR [#5522](https://github.com/spring-projects/spring-batch/pull/5522) の diff でも同じ内容になっています。

**本体の修正**（`DelimitedLineTokenizer`）:
- `substringWithTrimmedWhitespaceAndQuotesIfQuotesPresent` の条件を `line.length() >= 2` から `len >= 2` に変更。
- これにより、引用符1文字のトークンは引用符除去の対象とならず、リテラルの `"` として返されます。

**テストの追加**（`DelimitedLineTokenizerTests`）:
- `testTokenizeWithLoneQuoteCharacterField`: `a,"` が2フィールドで、2フィールド目が `"` になることを検証。
- `testTokenizeWithLoneQuoteCharacterLine`: `"` が1フィールドで `"` になることを検証（修正前から動作していた挙動の回帰確認）。

**issue と diff の齟齬**: 特にありません。issue は「PR を送る予定」と述べており、diff はその PR に対応します。なお diff には著作権年表記の更新（2023→2026）も含まれますが、挙動には無関係です。

## バグの発生タイミング

- **発生バージョン**: issue には「`cb69762` 時点の `main`（6.0.x）で確認、5.x にも存在」とあります。バグが最初に混入したバージョンは入力からは特定できません。
- **発生コミット**: 混入コミットも入力からは特定できません。`cb69762` は確認時点の `main` の先頭コミットであり、混入コミットではありません。
- **修正の扱い**: マイルストーンは 6.1.0-RC1、ラベルに `for: backport-to-6.0.x` が付いています。5.x への対応状況は入力に記載がありません。
