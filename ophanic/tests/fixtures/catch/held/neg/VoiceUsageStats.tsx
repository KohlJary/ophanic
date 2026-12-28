export function VoiceUsageStats({ serverId, minutes, peak }: { serverId: string; minutes: number; peak: number }) {
  return (
    <section className="voice-usage" data-server={serverId}>
      <h3>Voice this week</h3>
      <p>{Math.round(minutes / 60)} hours in calls · peak {peak} people at once</p>
    </section>
  );
}
