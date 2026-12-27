*このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.5)によって2026年12月27日に生成されました。*

## 課題概要

`DelimitedLineTokenizer` が、引用符文字（`"`）1文字だけのフィールドを含む行をトークン化すると `StringIndexOutOfBoundsException` をスローする、という課題です（[#5519](https://github.com/spring-projects/spring-batch/issues/5519)）。

再現コード:

```java
new DelimitedLineTokenizer().tokenize("a,\"");
// java.lang.StringIndexOutOfBoundsException: Range [3, 2) out of bounds for length 3
```

同じ `"` 1文字でも、行全体が `"` だけなら従来から動作し、複数フィールドのうちの1つの場合だけ失敗するという不整合がありました。期待される結果は、`a,"` の2フィールド目がリテラルの `"` になることです。

業務への影響（想定）: 入力に明記された内容ではなく推測ですが、`FlatFileItemReader` でフラットファイルを読む際、CSV の末尾列などに `"` だけの値が入ると、その行の読み込みで `StringIndexOutOfBoundsException` が発生し、ステップが失敗しうます。行全体が `"` だけの場合は従来どおり読み込めます。

## 原因

引用符で囲まれたフィールドかどうかを判定する条件が、フィールドの長さではなく行全体の長さを見ていました。

```java
if ((line.length() >= 2) && isQuoteCharacter(line.charAt(start))
        && isQuoteCharacter(line.charAt(start + len - 1))) {
```

そのため、`a,"` のように行全体が2文字以上あると、`"` 1文字のフィールドも「引用符で囲まれている」と誤判定されます。続く引用符を削る処理で切り出す範囲がマイナスになり、例外が発生していました。行全体が `"` だけの場合は行の長さが1のため誤判定されず、問題が出ていませんでした。

## 対応方針

`"` 1文字のフィールドは引用符として扱わず、リテラルの `"` として返すよう変更します。これにより、`a,"` のような行でも例外にならず、2フィールド目が `"` として返ります。行全体が `"` の場合など、他の挙動は変わりません。具体的には、判定条件を行全体の長さではなくフィールドの長さ（`len >= 2`）で見るようにします。issue 本文の方針と PR [#5522](https://github.com/spring-projects/spring-batch/pull/5522) の diff は同じ内容です。

テストは、`a,"` と `"` のどちらのケースにも追加しています。

## バグの発生タイミング

5.x と 6.0.x に存在し、6.1.0-RC1 で修正されます。6.0.x へのバックポートは予定されています（`for: backport-to-6.0.x` ラベルあり）。混入時期は不明です。
