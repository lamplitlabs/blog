// Streaming proxy, .NET side. dotnet TtftProxy.dll --urls URL --upstream URL --secret S --relay MODE
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.WebUtilities;

var builder = WebApplication.CreateBuilder(args);
builder.Logging.ClearProviders();
var app = builder.Build();
var upstream = builder.Configuration["upstream"]!;
var secret = Encoding.UTF8.GetBytes(builder.Configuration["secret"]!);
var relay = builder.Configuration["relay"]!;
var client = new HttpClient(new SocketsHttpHandler { UseProxy = false });

app.MapPost("/v1/chat/completions", async (HttpContext ctx) =>
{
    var ct = ctx.RequestAborted;
    if (!Authorized(ctx.Request.Headers.Authorization.ToString())) { ctx.Response.StatusCode = 401; return; }

    using var buffer = new MemoryStream();
    await ctx.Request.Body.CopyToAsync(buffer, ct);
    using (var json = JsonDocument.Parse(buffer.GetBuffer().AsMemory(0, (int)buffer.Length)))
        if (!json.RootElement.GetProperty("stream").GetBoolean()) { ctx.Response.StatusCode = 400; return; }

    using var request = new HttpRequestMessage(HttpMethod.Post, upstream)
    {
        Content = new ByteArrayContent(buffer.GetBuffer(), 0, (int)buffer.Length)
    };
    request.Content.Headers.ContentType = new("application/json");

    // Without ResponseHeadersRead, SendAsync returns only when the whole body is in memory.
    var until = relay == "whole-body" ? HttpCompletionOption.ResponseContentRead : HttpCompletionOption.ResponseHeadersRead;
    using var response = await client.SendAsync(request, until, ct);
    ctx.Response.ContentType = "text/event-stream";
    await using var body = await response.Content.ReadAsStreamAsync(ct);

    switch (relay)
    {
        case "write":           // no FlushAsync anywhere
        case "whole-body":
        {
            var chunk = new byte[4096];
            int n;
            while ((n = await body.ReadAsync(chunk, ct)) > 0)
                await ctx.Response.Body.WriteAsync(chunk.AsMemory(0, n), ct);
            break;
        }
        case "write-flush":     // the same, with the flush that is often recommended
        {
            var chunk = new byte[4096];
            int n;
            while ((n = await body.ReadAsync(chunk, ct)) > 0)
            {
                await ctx.Response.Body.WriteAsync(chunk.AsMemory(0, n), ct);
                await ctx.Response.Body.FlushAsync(ct);
            }
            break;
        }
        case "stream-writer":   // a StreamWriter has a buffer of its own
        {
            using var reader = new StreamReader(body);
            await using var writer = new StreamWriter(ctx.Response.Body);
            while (await reader.ReadLineAsync(ct) is { } line)
                await writer.WriteAsync(line + "\n");
            break;
        }
        default: throw new ArgumentException(relay);
    }
});
app.Run();

// HS256 by hand, so that both proxies do the same work and need no package.
bool Authorized(string header)
{
    if (!header.StartsWith("Bearer ")) return false;
    var token = header.AsSpan(7);
    int dot = token.LastIndexOf('.');
    if (dot < 0) return false;
    var expected = HMACSHA256.HashData(secret, Encoding.ASCII.GetBytes(token[..dot].ToString()));
    if (!CryptographicOperations.FixedTimeEquals(expected, WebEncoders.Base64UrlDecode(token[(dot + 1)..].ToString()))) return false;
    var claims = token[..dot].ToString().Split('.')[1];
    using var json = JsonDocument.Parse(WebEncoders.Base64UrlDecode(claims));
    return json.RootElement.GetProperty("exp").GetInt64() > DateTimeOffset.UtcNow.ToUnixTimeSeconds();
}
