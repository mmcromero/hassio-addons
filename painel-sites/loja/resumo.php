/**
 * Painel dos Sites: resumo só de leitura para o painel do Home Assistant.
 * Devolve somas por dia (visitas do Jetpack e pedidos pagos). Nunca devolve pedido, cliente ou endereço.
 * Só responde por HTTPS e a quem tem a chave, que vem no cabeçalho, nunca no endereço; aqui fica apenas o resumo SHA-256 dela. Para desligar, desative este trecho.
 */
add_action(
	'rest_api_init',
	static function () {
		register_rest_route(
			'painel-sites/v1',
			'/resumo',
			array(
				'methods'             => 'GET',
				'permission_callback' => static function ( $pedido ) {
					$chave = (string) $pedido->get_header( 'X-Painel-Chave' );
					return is_ssl() && '' !== $chave && hash_equals( 'RESUMO_DA_CHAVE', hash( 'sha256', $chave ) );
				},
				'callback'            => static function ( $pedido ) {
					global $wpdb;
					do_action( 'litespeed_control_set_nocache', 'painel-sites' );
					$dias    = max( 1, min( 90, (int) $pedido->get_param( 'dias' ) ) );
					$desde   = wp_date( 'Y-m-d', time() - ( $dias - 1 ) * DAY_IN_SECONDS );
					$visitas = null;
					if ( class_exists( '\Automattic\Jetpack\Stats\WPCOM_Stats' ) ) {
						$r = ( new \Automattic\Jetpack\Stats\WPCOM_Stats() )->get_visits(
							array(
								'unit'     => 'day',
								'quantity' => $dias,
								'date'     => wp_date( 'Y-m-d' ),
							)
						);
						if ( is_array( $r ) && isset( $r['fields'], $r['data'] ) && is_array( $r['data'] ) ) {
							$c = array_flip( $r['fields'] );
							if ( isset( $c['period'], $c['views'], $c['visitors'] ) ) {
								$visitas = array();
								foreach ( $r['data'] as $l ) {
									$visitas[ $l[ $c['period'] ] ] = array(
										'visitas' => (int) $l[ $c['visitors'] ],
										'paginas' => (int) $l[ $c['views'] ],
									);
								}
							}
						}
					}
					$vendas = null;
					if ( function_exists( 'wc_get_is_paid_statuses' ) ) {
						$pagos  = array_map(
							static function ( $s ) {
								return 'wc-' . $s;
							},
							wc_get_is_paid_statuses()
						);
						$marcas = implode( ',', array_fill( 0, count( $pagos ), '%s' ) );
						$t      = $wpdb->prefix . 'wc_order_stats';
						// Pedido pago soma; devolução parcial desconta; pedido devolvido por inteiro sai da conta.
						$linhas = $wpdb->get_results(
							$wpdb->prepare(
								"SELECT DATE(COALESCE(s.date_paid, s.date_created)) AS dia, SUM(s.parent_id = 0) AS pedidos, SUM(s.net_total) AS liquido
								 FROM $t s LEFT JOIN $t p ON s.parent_id > 0 AND p.order_id = s.parent_id
								 WHERE COALESCE(s.date_paid, s.date_created) >= %s AND IF(s.parent_id > 0, p.status, s.status) IN ($marcas)
								   AND IF(s.parent_id > 0, p.net_total, s.net_total) > 0
								 GROUP BY dia",
								array_merge( array( $desde ), $pagos )
							)
						);
						if ( ! $wpdb->last_error && is_array( $linhas ) ) {
							$vendas = array();
							foreach ( $linhas as $l ) {
								$vendas[ $l->dia ] = array(
									'pedidos'  => (int) $l->pedidos,
									'centavos' => (int) round( 100 * (float) $l->liquido ),
								);
							}
						}
					}
					$resposta = new WP_REST_Response(
						array(
							'formato' => 1,
							'visitas' => null === $visitas ? null : (object) $visitas,
							'vendas'  => null === $vendas ? null : (object) $vendas,
						)
					);
					$resposta->header( 'Cache-Control', 'no-store, private' );
					return $resposta;
				},
			)
		);
	}
);
