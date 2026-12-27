*（このドキュメントは生成AI(GitHub Copilot / Claude Sonnet 5.5)によって2026年12月27日に生成されました）*

# strictモードの FixedLengthTokenizer が、オープンエンドの範囲が最初の範囲の最小値以前から始まる場合に行を拒否する

**Issue番号**: #5518
**状態**: closed | **作成者**: hunseonglee | **作成日**: 2026-09-03
**ラベル**: in: infrastructure, type: bug, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-RC1
**URL**: https://github.com/spring-projects/spring-batch/issues/5518

## 内容

**バグの説明**
`FixedLengthTokenizer#setColumns` のJavadocには、「最後の範囲がオープンの場合、行の残りの部分は（strictフラグの設定に関係なく）そのカラムに読み込まれます」と記載されています。しかし、`calculateMaxRange` は、上限のない範囲の最小値がこれまでに見た最大値より*厳密に大きい*場合にのみ、トークナイザーをオープンとしてマークします。

```java
upperBound = range.getMin();
if (upperBound > maxRange) {
    open = true;
}
```

`maxRange` は `ranges[0].getMin()` で初期化されるため、単一のオープンエンドのカラム、つまり `setColumns(new Range(1))`（「行全体を1つのフィールドに読み込む」）では `open` が一度も設定されません。また、上限のない範囲の最小値がこれまでに見た最大値以下になるような範囲の順序（範囲は順序に依存しないとドキュメントされています。例: `new Range(11), new Range(1, 10)`）でも同じ問題が発生します。その結果、オープンな範囲が行の残りを吸収するはずであるにもかかわらず、より長い行はstrictモードで `IncorrectLineLengthException` により失敗します。

**環境**
`cb69762` 時点の Spring Batch `main`（6.0.x）。5.x でも再現可能です。JDK 21。

**再現手順**
```java
FixedLengthTokenizer tokenizer = new FixedLengthTokenizer();
tokenizer.setColumns(new Range(1));
tokenizer.tokenize("H1        12345678       1234567890");
// IncorrectLineLengthException: Line is longer than max range 1
```

**期待される動作**
ドキュメントどおり、上限のない範囲の最小値が他の範囲に対してどこに位置していても、オープンエンドの範囲は行の残りを吸収します。修正とテストを含むPRを提出する予定です。
