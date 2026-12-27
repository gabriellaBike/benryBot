using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Text.Json;
using System.Threading;
using System.Threading.Channels;
using System.Threading.Tasks;
using DMCBK.PluginSdk;
using Microsoft.Extensions.Logging;
using Umpk.Client.Events;
using Umpk.Text;

public sealed class BenryBot : IPlugin
{
    private readonly CancellationTokenSource _stop = new();
    private PluginContext _context = null!;
    private TcpListener? _listener;
    private Channel<string>? _outbox;
    private DateTime _lastFix;
    private int _fixing;
    private int _joins;

    public void Configure(PluginDescriptor descriptor)
    {
        descriptor.Id = "benrybot";
        descriptor.Version = "1.0.0";
        descriptor.ApiVersion = PluginApiVersion.Major;
    }

    public Task ActivateAsync(PluginContext context)
    {
        _context = context;
        if (!int.TryParse(Environment.GetEnvironmentVariable("BENRYBOT_PORT"), out int port))
        {
            context.Logger.LogWarning("benrybot: run start.py instead of opening mcc directly");
            return Task.CompletedTask;
        }

        context.SessionStarted += (_, e) =>
        {
            _joins++;
            e.Session.Events.Subscribe<ChatMessageReceived>(OnChat);
        };
        context.Cron.Every(TimeSpan.FromSeconds(1), () => _ = SendStatus());

        _listener = new TcpListener(IPAddress.Loopback, port);
        _listener.Start();
        _ = Listen();
        return Task.CompletedTask;
    }

    public Task DeactivateAsync(CancellationToken ct)
    {
        _stop.Cancel();
        _listener?.Stop();
        return Task.CompletedTask;
    }

    private async Task Listen()
    {
        while (!_stop.IsCancellationRequested)
        {
            try
            {
                using TcpClient client = await _listener!.AcceptTcpClientAsync(_stop.Token);
                await Serve(client);
            }
            catch (Exception e) when (e is IOException or InvalidOperationException)
            {
                _context.Logger.LogDebug(e, "benrybot: bridge disconnected");
            }
            catch (OperationCanceledException)
            {
                return;
            }
            finally
            {
                _outbox = null;
            }
        }
    }

    private async Task Serve(TcpClient client)
    {
        using var reader = new StreamReader(client.GetStream());
        using var writer = new StreamWriter(client.GetStream()) { AutoFlush = true };

        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(_stop.Token);
        timeout.CancelAfter(5000);
        try
        {
            if (await reader.ReadLineAsync(timeout.Token) != Environment.GetEnvironmentVariable("BENRYBOT_KEY"))
                return;
        }
        catch (OperationCanceledException) when (!_stop.IsCancellationRequested)
        {
            return;
        }

        var outbox = Channel.CreateUnbounded<string>();
        _outbox = outbox;
        _ = Write(writer, outbox.Reader);
        try
        {
            while (await reader.ReadLineAsync(_stop.Token) is { } line)
                await Say(line);
        }
        finally
        {
            outbox.Writer.TryComplete();
        }
    }

    private static async Task Write(StreamWriter writer, ChannelReader<string> lines)
    {
        try
        {
            await foreach (string line in lines.ReadAllAsync())
                await writer.WriteLineAsync(line);
        }
        catch (Exception e) when (e is IOException or InvalidOperationException)
        {
        }
    }

    private async Task Say(string line)
    {
        try
        {
            await _context.Game.Chat.SendAsync(line, _stop.Token);
        }
        catch (Exception e) when (e is not OperationCanceledException)
        {
            _context.Logger.LogWarning("benrybot: couldn't send chat: {Error}", e.Message);
        }
    }

    private void Send(object data) => _outbox?.Writer.TryWrite(JsonSerializer.Serialize(data));

    private async Task SendStatus()
    {
        if (_outbox is null)
            return;
        if (_context.CurrentSession is not { } session)
        {
            Send(new { type = "status", online = false });
            return;
        }

        try
        {
            var tab = await _context.Game.Player.GetTabListAsync();
            var info = await _context.Game.Session.GetInfoAsync();
            Send(new
            {
                type = "status",
                online = true,
                joins = _joins,
                me = session.State.Self.Username,
                players = tab.Entries.Where(p => p.Listed).Select(p => p.Name),
                tps = info.TpsEstimate,
            });
        }
        catch (Exception e)
        {
            _context.Logger.LogDebug(e, "benrybot: no status");
        }
    }

    private void OnChat(ChatMessageReceived message)
    {
        if (message.IsOverlay || message.TargetName is not null)
            return;

        string text = message.Message.ToPlainText(_context.Translations);
        string? name = message.SenderName?.ToPlainText(_context.Translations);

        if (name is not null && message.Category is ChatCategory.Player or ChatCategory.Disguised)
        {
            if (text.StartsWith($"{name} whispers to you") || text.StartsWith("You whisper to"))
                return;
            string body = message.Body.ToPlainText(_context.Translations);
            Send(new { type = text.StartsWith("* ") ? "me" : "chat", name, text = body });
            return;
        }

        var content = message.Message.Content as TranslatableContent;
        string key = content?.Key ?? "";

        if (key == "chat.type.emote" && content!.Args.Count == 2)
        {
            Send(new
            {
                type = "me",
                name = content.Args[0].ToPlainText(_context.Translations),
                text = content.Args[1].ToPlainText(_context.Translations),
            });
            return;
        }

        if (key is "chat.disabled.chain_broken" or "chat.disabled.invalid_signature")
            _ = FixChat();
        Send(new { type = "system", key, text });
    }

    private async Task FixChat()
    {
        if (Interlocked.Exchange(ref _fixing, 1) == 1)
            return;
        try
        {
            TimeSpan wait = _lastFix.AddMinutes(1) - DateTime.UtcNow;
            if (wait < TimeSpan.FromSeconds(2))
                wait = TimeSpan.FromSeconds(2);
            _context.Logger.LogWarning("benrybot: server stopped taking chat, rejoining in {Wait:0}s", wait.TotalSeconds);
            await Task.Delay(wait, _stop.Token);

            while (!await Rejoin())
                await Task.Delay(TimeSpan.FromSeconds(30), _stop.Token);
        }
        catch (OperationCanceledException)
        {
        }
        finally
        {
            _lastFix = DateTime.UtcNow;
            _fixing = 0;
        }
    }

    private async Task<bool> Rejoin()
    {
        try
        {
            await _context.Client.ReconnectAsync(ct: _stop.Token);
            return true;
        }
        catch (Exception e) when (!_stop.IsCancellationRequested)
        {
            _context.Logger.LogWarning("benrybot: couldn't rejoin: {Error}", e.Message);
            return false;
        }
    }
}
