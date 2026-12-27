*このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.5)によって2026年12月27日に生成されました。*

## 課題概要

固定長ファイルを読み込む `FixedLengthTokenizer` で、オープンエンドの範囲（上限のない `Range`、例: `new Range(1)`）を指定しているのに、strictモード（デフォルト）で長い行が `IncorrectLineLengthException` により拒否されるバグです（[#5518](https://github.com/spring-projects/spring-batch/issues/5518)）。

**補足**: strictモードでは、行が定義した範囲より長いと例外になります。ただし `setColumns` のJavadocには「最後の範囲がオープンの場合、行の残りはstrictフラグに関係なくそのカラムに読み込まれる」と書かれており、実際の挙動がこのドキュメントと食い違っています。

再現コード（issue記載）:

```java
FixedLengthTokenizer tokenizer = new FixedLengthTokenizer();
tokenizer.setColumns(new Range(1));
tokenizer.tokenize("H1        12345678       1234567890");
// IncorrectLineLengthException: Line is longer than max range 1
```

影響を受けるパターン:

- `setColumns(new Range(1))`（行全体を1フィールドで読む）: 期待は行全体が1フィールドに入ることですが、修正前は長い行で `IncorrectLineLengthException` になっていました。
- `setColumns(new Range(11), new Range(1, 10))`（オープン範囲が先頭にある順序）: 期待は範囲の順序に依存せず11桁目以降が吸収されることですが、修正前は長い行で `IncorrectLineLengthException` になっていました。

`Range` を1つだけ指定している場合や、オープン範囲を先頭に書いている場合は、この問題に当たっていないか確認してください。

## 原因

オープン範囲の開始桁が、それまでの最大桁以下だと、トークナイザーがオープンとして扱われませんでした。`Range` が1つだけの場合は、自分自身と比べて等しくなるため条件が成立しません。

```java
upperBound = range.getMin();
if (upperBound > maxRange) {
    open = true;
}
```

この条件は `calculateMaxRange` にあり、オープンと判定されないまま行長チェックが厳格に働いていました。

## 対応方針

PR [#5521](https://github.com/spring-projects/spring-batch/pull/5521) で次のように直しています。

- `FixedLengthTokenizer#calculateMaxRange` で、上限なし範囲の場合に `if (upperBound > maxRange)` の条件を外し、無条件に `open = true` とする。これにより、オープン範囲の開始桁が他の範囲に対してどこにあっても、行の残りを吸収する。
- `FixedLengthTokenizerTests` に、単独のオープン範囲と、オープン範囲が先頭にある順序の2ケースを追加。

期待動作はissueと一致しています。

アップグレード後は、これまで例外で弾かれていた長い行が正常に読み込まれます。長い行を例外で検知する運用や、それを前提にしたテストがあれば見直してください。

本件には `for: backport-to-6.0.x` ラベルが付いていますが、6.0.x への実際のバックポート状況は入力からは不明です。マイルストーンは 6.1.0-RC1 です。

## バグの発生タイミング

- **発生バージョン**: 6.0.x（`main`）で確認されました。5.x でも再現します。それ以前のバージョンについては、入力からは不明です。
- **バグが発生したコミット**: バグを入れたコミットは不明です。
