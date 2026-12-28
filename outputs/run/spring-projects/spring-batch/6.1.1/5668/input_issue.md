# "Unit Testing" chapter title does not match its content

**Issue番号**: #5668
**状態**: closed | **作成者**: benelog | **作成日**: 2026-11-16
**ラベル**: in: documentation, type: enhancement
**マイルストーン**: 6.1.1
**URL**: https://github.com/spring-projects/spring-batch/issues/5668

## 内容

The [Unit Testing](https://docs.spring.io/spring-batch/reference/testing.html) chapter is titled "Unit Testing", but most of it is about tests that load the job's `ApplicationContext` and run a job or a step. Its introduction says so itself: "The Spring core documentation covers how to unit and integration test with Spring in great detail, so it will not be repeated here. It is important, however, to think about how to “end to end” test a batch job, which is what this chapter covers." Of the five sections, only "Mocking Domain Objects" shows a test that creates its objects with `new` and does not use Spring.

The Spring Framework reference draws the line differently. Its [Unit Testing](https://docs.spring.io/spring-framework/reference/testing/unit.html) section describes tests "with objects instantiated by using the `new` operator, without Spring or any other container", and tests that load an `ApplicationContext` through the Spring TestContext Framework are covered in [Integration Testing](https://docs.spring.io/spring-framework/reference/testing/integration.html). Spring Batch users read both references, so the same term covering different scopes is confusing. For example, a reader who follows "Creating a Unit Test Class" ends up with a test that loads the whole job configuration, which the Spring Framework reference would call an integration test.

The Spring Batch documentation is not consistent about this either: the page file is `testing.adoc` with the anchor `testing`, and the [index page](https://docs.spring.io/spring-batch/reference/index.html) links to it as "Unit and Integration Testing", while the page title and the navigation say "Unit Testing".

My guess is that the title comes from calling every test written with JUnit a unit test. The chapter has been titled "Unit Testing" since the 1.x reference, where the End To End Testing section introduced a test that runs `fixedLengthImportJob` and checks the database as "the following unit test code". Today, the class that "Creating a Unit Test Class" sets up is still named `SkipSampleFunctionalTests`.

## Proposed changes

In `spring-batch-docs/modules/ROOT/pages/testing.adoc`:

- Chapter title `= Unit Testing`: either `= Testing`, which matches the file name and the anchor, or `= Unit and Integration Testing`, which matches the index page. Either works for me.
- Section title `== Creating a Unit Test Class` → `== Creating a Test Class`, keeping the `creatingUnitTestClass` anchor so that existing links keep working.
- "For the unit test to run a batch job, the framework must load the job's `ApplicationContext`." → "For a test to run a batch job, the framework must load the job's `ApplicationContext`."

The other occurrences of "unit test" can stay: the introduction uses the term in its general sense, and "Mocking Domain Objects" shows tests that are unit tests in the Spring Framework sense.

The text above is the same in 6.0.6 and `main`. I will open a PR with these changes.


## コメント

### コメント 1 by benelog (2026-11-16)

@fmbenhassine I opened #5669 for this. Since it changes the chapter title shown in the navigation, I think Spring Batch 6.1 or 7.0 would be a good time for it rather than a 6.0.x patch release. The page URL stays the same because the file is already `testing.adoc`, and the PR keeps the `creatingUnitTestClass` anchor. If you prefer to also rename that anchor to match the new section title, that would change the section's URL, which is another reason to do it in a new version. The PR uses `= Testing` as the chapter title, and I can switch it to `= Unit and Integration Testing` if you prefer.


### コメント 2 by fmbenhassine (2026-12-09)

Thank you for raising this. It's fine if the anchor is updated in a patch release. I planned this for 6.1.1.
