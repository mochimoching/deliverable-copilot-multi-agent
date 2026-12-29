*（このドキュメントは生成AI(Claude Code / Claude Opus 5.6)によって2026年12月29日 16:25:25に生成されました）*

# ChunkOrientedStepでロールバックされたチャンクが書き込み済みとしてカウントされ、ステップがCOMPLETEDになる（OptimisticLockExceptionのフォールトトレラントなリトライ）

**Issue番号**: #5509
**状態**: closed | **作成者**: danielzeliazkow | **作成日**: 2026-08-31
**ラベル**: type: bug, in: core, status: for-internal-team, for: backport-to-6.0.x
**マイルストーン**: 6.1.0-M2
**URL**: https://github.com/spring-projects/spring-batch/issues/5509

## 内容

 **バグの説明**

  ジョブをSpring Batch 5から6へ移行している際に、ステップがCOMPLETEDと報告するにもかかわらず、その書き込みがデータベースに一切存在しないというケースに遭遇しました。

  構成は、実行中のトランザクションをrollback-onlyとしてマークする例外に対して`.retry(...)`を設定した、フォールトトレラントな`ChunkOrientedStep`です。私のケースでは、その例外はライター内のJPAフラッシュによってスローされる`jakarta.persistence.OptimisticLockException`です。つまり、楽観的ロックの競合に対する5.xの通常のリトライパターンをそのまま移行したものです。

  発生する事象は次のとおりです。最初の書き込み試行が失敗し、永続化プロバイダーがトランザクションをrollback-onlyとしてマークします。その後、その場でのリトライ（in-place retry）は例外をスローせずに完了しますが、トランザクションはすでに失敗が確定しているため、もはや何も永続化できません。フラッシュの失敗後、Hibernateのインメモリ状態は試行された更新とすでに同期されています（`@Version`はインクリメントされ、エンティティはもうダーティではありません）。そのため、次のフラッシュは何も行わないか、または`WHERE version = ?`が並行して更新された行に一致するUPDATEを発行します。失敗が再び表面化することはないため、リトライの枯渇、スキップ、チャンクスキャンは一切作動しません。続いて`doExecute`は`isRollbackOnly()`の分岐に到達し、さらにステータスをローカルでrollback-onlyとしてマークし（これによりトランザクションマネージャーは`UnexpectedRollbackException`をスローせずにロールバックを実行します）、トランザクションを暗黙のうちにロールバックして、次のチャンクへ進みます。

  観測される結果こそが、実害のある部分です。ステップはCOMPLETEDで終了し、`writeCount`と`commitCount`はインクリメントされ、`rollbackCount`は0のままです。つまり、ステップのメタデータは成功をはっきりと主張しているのに、チャンクの書き込みは一つもデータベースに到達していません。

  ```                                                                                                                                                                                                                                        
  status        = COMPLETED                                                                                                                                                                                                                  
  writeCount    = 1                                                                                                                                                                                                                          
  commitCount   = 1                                                                                                                                                                                                                          
  rollbackCount = 0                                                                                                                                                                                                                          
  db value      = unchanged                                                                                                                                                                                                                  
  ```                                                                                                                                                                                                                                        

  なお、これは実際にはリトライやHibernate固有の仕様に依存するものではありません。チャンクの外に例外が出ないままトランザクションがrollback-onlyになる経路であれば（たとえば、ライターが自身で例外をキャッチして処理する場合）、どれでも同じようにチャンク全体が暗黙のうちに破棄されます。楽観的ロックとリトライの組み合わせは、この問題に遭遇する現実的な例の一つにすぎません。

  非推奨の`TaskletStep`/`FaultTolerantChunkProcessor`エンジンでは、同一の設定で実際に回復していました。失敗によってチャンクがロールバックされ、ステートフルリトライが新しいトランザクションでチャンクを再実行していたのです。リトライのセマンティクスが、ロールバックして再実行する方式から、チャンクのトランザクション内でその場でリトライする方式に変わったことは、リファレンスドキュメントにも6.0の移行ガイドにも記載されていません。

  **環境**

  - Spring Batch 6.0.5
  - Spring Framework 7.0.8
  - Hibernate ORM 7.4.5.Final（`JpaTransactionManager`を使用）
  - Java 25

 **再現手順**

  1. `.faultTolerant().retry(OptimisticLockException.class).retryLimit(3)`、`JpaTransactionManager`、およびIDでエンティティをロードして変更しフラッシュするライターを使用して、チャンク指向ステップを設定します。
  2. ライターの読み取りとフラッシュの間に、並行するトランザクションでエンティティの`@Version`を更新させます。
  3. 書き込みの1回目の試行で、フラッシュから`OptimisticLockException`がスローされます。この時点でトランザクションはrollback-onlyになります。
  4. リトライが同じトランザクション内でライターを再度呼び出します。これは例外なしで完了します（永続化コンテキストには試行された更新がすでに反映されているため、フラッシュすべきものが残っていません）。
  5. チャンクは「正常に」終了し、`doExecute`は`isRollbackOnly()`を検知して暗黙のうちにロールバックし、ステップが完了します。

  **期待される動作**

  トランザクションがロールバックされたチャンクについて、ステップがCOMPLETEDと報告することは決してあってはなりません。トランザクションが参加者によってrollback-onlyとしてマークされた場合（この分岐を正当に使用する、ステップ自身のスキャンモードへの移行経路とは異なる場合）、5.xと同様に、ステップがそのチャンクを失敗させることを期待します。少なくとも、ロールバックはメタデータで確認できるべきです。すなわち、`rollbackCount`がインクリメントされ、破棄された書き込みは`writeCount`にカウントされず、ステップがCOMPLETEDで終了しないようにすべきです。

 **最小限の完全な再現可能サンプル**

  自己完結型の失敗するテストです。依存関係は`spring-batch-core`、`spring-orm`、`hibernate-core`、`hsqldb`、JUnit 5、AssertJです。最後のアサーションは「writeCount > 0 でCOMPLETEDとなったステップは、その書き込みを永続化していなければならない」ことを表しており、`expected: "updated by batch" but was: "original"`で失敗します。

  ```java                                                                                                                                                                                                                                    
  @Entity                                                                                                                                                                                                                                    
  @Table(name = "REPRO_PERSON")                                                                                                                                                                                                              
  public class ReproPerson {                                                                                                                                                                                                                 
                                                                                                                                                                                                                                             
      @Id                                                                                                                                                                                                                                    
      private Long id;                                                                                                                                                                                                                       
                                                                                                                                                                                                                                             
      @Version                                                                                                                                                                                                                               
      private long version;                                                                                                                                                                                                                  
                                                                                                                                                                                                                                             
      @Column(name = "NAME")                                                                                                                                                                                                                 
      private String name;                                                                                                                                                                                                                   
                                                                                                                                                                                                                                             
      protected ReproPerson() {                                                                                                                                                                                                              
      }                                                                                                                                                                                                                                      
                                                                                                                                                                                                                                             
      public ReproPerson(Long id, String name) {                                                                                                                                                                                             
          this.id = id;                                                                                                                                                                                                                      
          this.name = name;                                                                                                                                                                                                                  
      }                                                                                                                                                                                                                                      
                                                                                                                                                                                                                                             
      public String getName() {                                                                                                                                                                                                              
          return name;                                                                                                                                                                                                                       
      }                                                                                                                                                                                                                                      
                                                                                                                                                                                                                                             
      public void setName(String name) {                                                                                                                                                                                                     
          this.name = name;                                                                                                                                                                                                                  
      }                                                                                                                                                                                                                                      
  }                                                                                                                                                                                                                                          
  ```                                                                                                                                                                                                                                        

  ```java                                                                                                                                                                                                                                    
  class ChunkRetrySilentLossReproTest {                                                                                                                                                                                                      
                                                                                                                                                                                                                                             
      private final DriverManagerDataSource dataSource =                                                                                                                                                                                     
              new DriverManagerDataSource("jdbc:hsqldb:mem:chunkretryrepro;hsqldb.tx=mvcc", "xxx", "");                                                                                                                                       
                                                                                                                                                                                                                                             
      private EntityManagerFactory entityManagerFactory;     

  @AfterEach                                                                                                                                                                                                                             
      void tearDown() {                                                                                                                                                                                                                      
          if (entityManagerFactory != null) {                                                                                                                                                                                                
              entityManagerFactory.close();                                                                                                                                                                                                  
          }                                                                                                                                                                                                                                  
      }                                                                                                                                                                                                                                      
                                                                                                                                                                                                                                             
      @Test                                                                                                                                                                                                                                  
      void retryOnlyOptimisticLockConfig_shouldNotReportCompletedWhenChunkWasRolledBack() throws Exception {                                                                                                                                 
          entityManagerFactory = createEntityManagerFactory();                                                                                                                                                                               
          JpaTransactionManager transactionManager = new JpaTransactionManager(entityManagerFactory);                                                                                                                                        
          new TransactionTemplate(transactionManager).executeWithoutResult(status ->                                                                                                                                                         
                  EntityManagerFactoryUtils.getTransactionalEntityManager(entityManagerFactory)                                                                                                                                              
                          .persist(new ReproPerson(1L, "original")));                                                                                                                                                                        
                                                                                                                                                                                                                                             
          AtomicInteger writeInvocations = new AtomicInteger();                                                                                                                                                                              
          ItemWriter<Long> writer = chunk -> {                                                                                                                                                                                               
              EntityManager entityManager =                                                                                                                                                                                                  
                      EntityManagerFactoryUtils.getTransactionalEntityManager(entityManagerFactory);                                                                                                                                         
              for (Long id : chunk) {                                                                                                                                                                                                        
                  entityManager.find(ReproPerson.class, id).setName("updated by batch");                                                                                                                                                     
              }                                                                                                                                                                                                                              
              if (writeInvocations.incrementAndGet() == 1) {                                                                                                                                                                                 
                  simulateConcurrentUpdateByAnotherProcess();                                                                                                                                                                                
              }                                                                                                                                                                                                                              
              // attempt 1: flush throws OptimisticLockException and marks the transaction rollback-only                                                                                                                                     
              // attempt 2 (in-place retry, same transaction): no exception -> "success"                                                                                                                                                     
              entityManager.flush();                                                                                                                                                                                                         
          };                                                                                                                                                                                                                                 
                                                                                                                                                                                                                                             
          JobRepository jobRepository = new ResourcelessJobRepository();                                                                                                                                                                     
          Step step = new StepBuilder("step", jobRepository).<Long, Long>chunk(10)                                                                                                                                                           
                  .transactionManager(transactionManager)                                                                                                                                                                                    
                  .reader(new ListItemReader<>(List.of(1L)))                                                                                                                                                                                 
                  .writer(writer)                                                                                                                                                                                                            
                  .faultTolerant()                                                                                                                                                                                                           
                  .retry(OptimisticLockException.class)                                                                                                                                                                                      
                  .retryLimit(3)                                                                                                                                                                                                             
                  .build();                                                                                                                                                                                                                  
                                                                                                                                                                                                                                             
          JobInstance jobInstance = jobRepository.createJobInstance("job", new JobParameters());                                                                                                                                             
          JobExecution jobExecution =                                                                                                                                                                                                        
                  jobRepository.createJobExecution(jobInstance, new JobParameters(), new ExecutionContext());                                                                                                                                
          StepExecution stepExecution = jobRepository.createStepExecution("step", jobExecution);                                                                                                                                             
                                                                                                                                                                                                                                             
          step.execute(stepExecution);                                                                                                                                                                                                       
                                                                                                                                                                                                                                             
          System.out.println("status        = " + stepExecution.getStatus());       // COMPLETED   
   System.out.println("writeCount    = " + stepExecution.getWriteCount());   // 1                                                                                                                                                     
          System.out.println("commitCount   = " + stepExecution.getCommitCount());  // 1                                                                                                                                                     
          System.out.println("rollbackCount = " + stepExecution.getRollbackCount());// 0                                                                                                                                                     
          System.out.println("writer invocations = " + writeInvocations.get());     // 2                                                                                                                                                     
          System.out.println("db name       = " + readNameByPlainJdbc());           // "original" -> update lost                                                                                                                             
                                                                                                                                                                                                                                             
          // A step that reports COMPLETED with writeCount > 0 must have persisted its writes                                                                                                                                                
          if (stepExecution.getStatus() == BatchStatus.COMPLETED && stepExecution.getWriteCount() > 0) {                                                                                                                                     
              assertThat(readNameByPlainJdbc()).isEqualTo("updated by batch");                                                                                                                                                               
          }                                                                                                                                                                                                                                  
      }                                                                                                                                                                                                                                      
                                                                                                                                                                                                                                             
      private void simulateConcurrentUpdateByAnotherProcess() throws Exception {                                                                                                                                                             
          try (Connection connection = dataSource.getConnection();                                                                                                                                                                           
               Statement statement = connection.createStatement()) {                                                                                                                                                                         
              statement.executeUpdate("update REPRO_PERSON set version = version + 1 where id = 1");                                                                                                                                         
          }                                                                                                                                                                                                                                  
      }                                                                                                                                                                                                                                      
                                                                                                                                                                                                                                             
      private String readNameByPlainJdbc() throws Exception {                                                                                                                                                                                
          try (Connection connection = dataSource.getConnection();                                                                                                                                                                           
               Statement statement = connection.createStatement();                                                                                                                                                                           
               ResultSet resultSet = statement.executeQuery("select NAME from REPRO_PERSON where id = 1")) {                                                                                                                                 
              resultSet.next();                                                                                                                                                                                                              
              return resultSet.getString(1);                                                                                                                                                                                                 
          }                                                                                                                                                                                                                                  
      }                                                                                                                                                                                                                                      
                                                                                                                                                                                                                                             
      private EntityManagerFactory createEntityManagerFactory() {                                                                                                                                                                            
          LocalContainerEntityManagerFactoryBean factoryBean = new LocalContainerEntityManagerFactoryBean();                                                                                                                                 
          factoryBean.setDataSource(dataSource);                                                                                                                                                                                             
          factoryBean.setPackagesToScan("repro");                                                                                                                                                                                            
          factoryBean.setJpaVendorAdapter(new HibernateJpaVendorAdapter());                                                                                                                                                                  
          Properties jpaProperties = new Properties();                                                                                                                                                                                       
          jpaProperties.put("hibernate.hbm2ddl.auto", "create");                                                                                                                                                                             
          jpaProperties.put("hibernate.jdbc.batch_size", "30");                                                                                                                                                                              
          factoryBean.setJpaProperties(jpaProperties);                                                                                                                                                                                       
          factoryBean.afterPropertiesSet();                                                                                                                                                                                                  
          return factoryBean.getObject();                                                                                                                                                                                                    
      }                                                                                                                                                                                                                                      
  }                                                                                                                                                                                                                                          
  ```                                                                 

## コメント

### コメント 1 by fmbenhassine (2026-08-31)

この課題を報告し、サンプルを提供していただきありがとうございます！

これもまた、Spring Batchが対処すべきJPA/Hibernate固有の課題です。この課題は`hibernate.jdbc.batch_size`が有効な場合にのみ発生します（提供していただいたテストは、このプロパティを省略すると成功することに注意してください）。実際、このプロパティがなければ、Hibernateはすべてのリトライ試行で正しく`OptimisticLockException`により失敗し続け、ステップは期待どおりに失敗します。しかし、バッチ処理を有効にすると、2回目の試行のフラッシュは**_暗黙のうちに_**例外をスローしません。そのため、トランザクションがroll-back onlyとしてマークされているにもかかわらず、Spring Batchは書き込みが成功したと誤認してしまいます。

とはいえ、これに応じてSpring Batchを修正する必要があります。修正は次のリリースで予定しています。
