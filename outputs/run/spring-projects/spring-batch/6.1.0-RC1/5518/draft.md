## 課題概要

固定長ファイルを読み込む `FixedLengthTokenizer` で、オープンエンドの範囲（上限のない `Range`、例: `new Range(1)`）を指定しているのに、strictモード（デフォルト）で長い行が `IncorrectLineLengthException` により拒否されるバグです（[#5518](https://github.com/spring-projects/spring-batch/issues/5518)）。

**補足**: `FixedLengthTokenizer` は、`Range` で指定した桁位置に基づいて1行をフィールドに分割します。strictモードでは、行が定義した範囲より長いと例外になります。ただし `setColumns` のJavadocには「最後の範囲がオープンの場合、行の残りはstrictフラグに関係なくそのカラムに読み込まれる」と書かれており、実際の挙動がこのドキュメントと食い違っています。

再現コード（issue記載）:

```java
FixedLengthTokenizer tokenizer = new FixedLengthTokenizer();
tokenizer.setColumns(new Range(1));
tokenizer.tokenize("H1        12345678       1234567890");
// IncorrectLineLengthException: Line is longer than max range 1
```

影響を受けるパターン:

| 設定例 | 期待される動作 | 修正前の挙動 |
|---|---|---|
| `setColumns(new Range(1))`（行全体を1フィールドで読む） | 行全体が1フィールドに入る | 長い行で `IncorrectLineLengthException` |
| `setColumns(new Range(11), new Range(1, 10))`（オープン範囲が先頭にある順序） | 範囲の順序に依存せず、11桁目以降が吸収される | 長い行で `IncorrectLineLengthException` |

業務上は、「行全体を1フィールドに読む」設定や、範囲の並びを入れ替えて定義している設定で、桁数の多い行がエラーになっていた可能性があります。

## 原因

`calculateMaxRange` が、上限のない範囲の最小値がそれまでの `maxRange` より**厳密に大きい**場合にだけ、トークナイザーをオープン（`open = true`）としていたためです。

```java
upperBound = range.getMin();
if (upperBound > maxRange) {
    open = true;
}
```

`maxRange` は `ranges[0].getMin()` で初期化されます。そのため次のようなケースで条件が成立せず、`open` が設定されませんでした。

- 単一のオープンエンド範囲（最初の範囲のminと同値になる）
- オープン範囲のminが、それまでに見た最大値以下になる順序

結果として、オープンと判定されないまま行長チェックが厳格に働いていました。

```plantuml
@startuml
title calculateMaxRange: 上限なし範囲の扱い
start
:上限なしの Range を検出\nupperBound = range.getMin();
partition 修正前 {
  if (upperBound > maxRange ?) then (yes)
    :open = true;
  else (no)
    :open は false のまま\n→ 長い行は例外;
  endif
}
partition 修正後 {
  :常に open = true;
}
stop
@enduml
```

## 対応方針

PR [#5521](https://github.com/spring-projects/spring-batch/pull/5521) の diff から読み取れる内容は次のとおりです。

- `FixedLengthTokenizer#calculateMaxRange` で、上限なし範囲の場合に `if (upperBound > maxRange)` の条件を外し、無条件に `open = true` とする。これにより、オープン範囲のminが他の範囲に対してどこにあっても、行の残りを吸収する。
- `FixedLengthTokenizerTests` にテストを2件追加。
  - `testLongerLinesSingleOpenRange`: `new Range(1)` 単独で、長い行全体が1フィールドに読み込まれる。
  - `testLongerLinesOpenRangeStartingAtFirstColumnMin`: `new Range(11), new Range(1, 10)` の順序でも、2フィールドに分割され、11桁目以降がオープン範囲に入る。
- 両ファイルの著作権年を2026に更新。

issue本文と diff の間に齟齬は見当たりません。issueの「修正とテストを含むPRを提出する予定」という記述と、diff の内容（修正1箇所とテスト2件）は一致しており、期待動作（範囲の順序に依存しない）と追加テストも整合しています。

アップグレード時の注意として、これまで例外になっていた長い行が、エラーにならず読み込まれるようになる可能性があります（diff からの推測）。本件は `for: backport-to-6.0.x` ラベルが付いていますが、6.0.x への実際のバックポート状況は入力からは不明です。マイルストーンは 6.1.0-RC1 です。

## バグの発生タイミング

- **発生バージョン**: issueでは、Spring Batch `main`（6.0.x）で確認され、5.x でも再現可能とされています。それ以前のバージョンについては、入力からは不明です。
- **バグが発生したコミット**: 入力からは特定できません（不明）。issue中の `cb69762` は再現を確認した時点の `main` のコミットであり、バグの混入コミットとは断定できません。
