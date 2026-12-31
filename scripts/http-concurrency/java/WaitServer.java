import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse.BodyHandlers;
import java.util.Arrays;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * The Java side: the JDK's own HTTP server and HTTP client, no framework.
 * Usage: WaitServer PORT DOWNSTREAM platform:N|virtual plain|synchronized
 * The handler is the same blocking code in every mode; only the executor changes.
 */
public class WaitServer {
    static HttpClient client;
    static HttpRequest request;

    static byte[] call() throws Exception {
        return client.send(request, BodyHandlers.ofByteArray()).body();
    }

    static final Object[] LOCKS = new Object[1 << 16];
    static final AtomicInteger next = new AtomicInteger();

    /**
     * Every request takes a lock of its own, so nobody queues for one, but it is
     * held across the wait. The locks are shared objects because the JIT may
     * remove a lock on an object that no other thread can see.
     */
    static byte[] callHoldingMonitor() throws Exception {
        synchronized (LOCKS[next.getAndIncrement() & (LOCKS.length - 1)]) {
            return call();
        }
    }

    public static void main(String[] args) throws Exception {
        client = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).build();
        request = HttpRequest.newBuilder(URI.create(args[1])).build();
        Arrays.setAll(LOCKS, i -> new Object());
        boolean monitor = args[3].equals("synchronized");
        ExecutorService executor = args[2].equals("virtual")
            ? Executors.newVirtualThreadPerTaskExecutor()
            : Executors.newFixedThreadPool(Integer.parseInt(args[2].substring("platform:".length())));

        HttpServer server = HttpServer.create(
            new InetSocketAddress("127.0.0.1", Integer.parseInt(args[0])), 1024);
        server.setExecutor(executor);
        server.createContext("/wait", exchange -> {
            try (exchange) {
                byte[] body = monitor ? callHoldingMonitor() : call();
                exchange.getResponseHeaders().set("Content-Type", "application/json");
                exchange.sendResponseHeaders(200, body.length);
                exchange.getResponseBody().write(body);
            } catch (Exception e) {
                throw new java.io.IOException(e);
            }
        });
        server.start();
    }
}
