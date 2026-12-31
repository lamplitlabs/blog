# frozen_string_literal: true

# jekyll-theme-chirpy 7.6 ships `user-scalable=no` in its viewport tag, which
# stops readers from pinching to enlarge the text (WCAG 1.4.4). Drop it from the
# built pages; copying the theme's whole head.html for one word would have to be
# re-synced on every upgrade. tools/test.sh (check_zoom_allowed) guards this.
Jekyll::Hooks.register %i[pages posts documents], :post_render do |doc|
  next unless doc.output_ext == ".html"

  doc.output = doc.output.sub("user-scalable=no initial-scale=1", "initial-scale=1")
end
