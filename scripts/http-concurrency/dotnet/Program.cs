// The .NET side of both posts. Usage: dotnet EchoApi.dll --urls URL [--downstream URL]
var builder = WebApplication.CreateBuilder(args);
builder.Logging.ClearProviders();
var app = builder.Build();

var downstream = builder.Configuration["downstream"] ?? "http://127.0.0.1:9000/";
var client = new HttpClient(new SocketsHttpHandler { UseProxy = false });

// The three ways to wait for the downstream.
Task<string> Async() => client.GetStringAsync(downstream);              // the thread goes back to the pool
string SyncOverAsync() => client.GetStringAsync(downstream).Result;     // the pool thread waits for a Task
string Blocking()                                                       // the pool thread waits for the socket
{
    using var response = client.Send(new HttpRequestMessage(HttpMethod.Get, downstream));
    using var reader = new StreamReader(response.Content.ReadAsStream());
    return reader.ReadToEnd();
}

// Go vs .NET: decode, maybe wait, encode the same value again.
app.MapPost("/echo", (Req r) => Results.Json(r));
app.MapPost("/echo-async", async (Req r) => { await Async(); return Results.Json(r); });
app.MapPost("/echo-blocking", (Req r) => { Blocking(); return Results.Json(r); });

// Java vs .NET: wait and pass the answer on.
app.MapGet("/wait-async", async () => Results.Text(await Async(), "application/json"));
app.MapGet("/wait-blocking", () => Results.Text(Blocking(), "application/json"));
app.MapGet("/wait-sync-over-async", () => Results.Text(SyncOverAsync(), "application/json"));

app.Run();

record Req(int Id, string Name);
