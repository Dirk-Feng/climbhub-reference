package hub;

import java.util.UUID;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.testcontainers.images.builder.Transferable;
import org.testcontainers.mysql.MySQLContainer;

/** One disposable server per test JVM, independent databases. No mappings to the demo volumes. */
public enum IntegrationDatabase {
    SECURITY, CHECKOUT, MESSAGING, UPGRADE, EMPTY, BACKEND, AGENT15, AGENT16;

    private static final MySQLContainer SERVER;
    static {
        var ddl=new StringBuilder();
        for (var suite : values()) {
            ddl.append("CREATE DATABASE ").append(suite.name()).append("_it;\n")
               .append("GRANT ALL ON ").append(suite.name()).append("_it.* TO 'app_it'@'%';\n");
        }
        SERVER=new MySQLContainer("mysql:8.4")
            .withDatabaseName("bootstrap_it").withUsername("app_it").withPassword(UUID.randomUUID().toString())
            .withLabel("project","climbhub-v11-it")
            .withEnv("MYSQL_INITDB_SKIP_TZINFO","1")
            .withCopyToContainer(Transferable.of(ddl.toString()),"/docker-entrypoint-initdb.d/suites.sql")
            .withStartupAttempts(1).withStartupTimeoutSeconds(360).withConnectTimeoutSeconds(120);
        SERVER.start();
        Runtime.getRuntime().addShutdownHook(new Thread(SERVER::stop,"close-mysql-it"));
    }

    public String url() {
        String url=SERVER.getJdbcUrl().replace("/bootstrap_it","/"+name()+"_it");
        return url+(url.contains("?")?"&":"?")+"allowPublicKeyRetrieval=true&sslMode=DISABLED";
    }
    public String username() { return SERVER.getUsername(); }
    public String password() { return SERVER.getPassword(); }
    public void bind(DynamicPropertyRegistry props) {
        props.add("spring.datasource.url",this::url);
        props.add("spring.datasource.username",this::username);
        props.add("spring.datasource.password",this::password);
    }
}
